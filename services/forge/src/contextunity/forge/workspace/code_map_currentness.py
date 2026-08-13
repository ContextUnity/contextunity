"""Persisted Code Map currentness and stale-result projections."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal, Protocol

from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import EnqueueResult
from contextunity.forge.workspace.source_snapshot import source_snapshot

from .code_map import index_inventory
from .code_map.index_model import (
    MAX_SOURCE_BYTES,
    MAX_SOURCE_FILES,
    corpus_hash,
    discover_source_files,
    worktree_fingerprint,
)
from .code_map.index_schema import SCHEMA_VERSION
from .code_map.index_types import JsonObject
from .code_map_request import CURRENT_DEADLINE, QueryDeadline, QueryRequest
from .code_map_response import as_json_dict
from .contracts import CodeMapIndexState, CodeMapPendingResult, CodeMapStaleResult
from .exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceQueryTimeoutError,
    LocalEvidenceUnavailableError,
)
from .identity import LocalWorkspace

MAX_CODE_MAP_FILE_BYTES = 8 * 1024 * 1024
_QUERY_PROGRESS_OPCODES = 1_000

class EnqueueCodeMapRefresh(Protocol):
    """Write-owner callback injected by the public Code Map service."""

    def __call__(
        self, workspace: LocalWorkspace, *, force: bool, bypass_debounce: bool = False
    ) -> EnqueueResult: ...


def current(
    database: Path,
    digest: str | None,
    version: str,
    root: Path,
    git_fingerprint: str | None,
    *,
    check: Callable[[], None] | None = None,
    progress: Callable[[], int] | None = None,
) -> JsonObject | None:
    if not database.is_file():
        return None
    try:
        with sqlite3.connect(database) as connection:
            if progress is not None:
                connection.set_progress_handler(progress, _QUERY_PROGRESS_OPCODES)
            try:
                result, _state = current_in_snapshot(
                    connection,
                    digest=digest,
                    version=version,
                    root=root,
                    git_fingerprint=git_fingerprint,
                    check=check,
                )
                return result
            finally:
                if progress is not None:
                    connection.set_progress_handler(None, 0)
    except sqlite3.DatabaseError:
        return None
    return None


def current_in_snapshot(
    connection: sqlite3.Connection,
    *,
    digest: str | None,
    version: str,
    root: Path,
    git_fingerprint: str | None,
    check: Callable[[], None] | None = None,
) -> tuple[JsonObject | None, CodeMapIndexState]:
    """Validate one immutable SQLite read snapshot against a captured source revision."""
    if check is not None:
        check()
    if not index_inventory.canonical_schema_valid(connection):
        if check is not None:
            check()
        return None, "invalid"
    stored_digest = _metadata(connection, "corpus_hash")
    fingerprint_matches = (
        _metadata(connection, "worktree_fingerprint") == git_fingerprint
        if git_fingerprint is not None
        else stored_digest == digest
    )
    if _metadata(connection, "schema_version") != SCHEMA_VERSION:
        return None, "invalid"
    if not fingerprint_matches:
        return None, "stale"
    if not (
        stored_digest is not None
        and _metadata(connection, "index_version") == version
        and _metadata(connection, "root") == str(root)
        and _metadata(connection, index_inventory.SEMANTIC_INVENTORY_DIGEST_METADATA_KEY)
        is not None
        and _metadata(connection, index_inventory.SEMANTIC_INVENTORY_COUNTS_METADATA_KEY)
        is not None
        and _metadata(connection, index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY)
        is not None
        and _metadata(connection, index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY)
        is not None
    ):
        return None, "stale"
    if not index_inventory.persisted_inventory_metadata_valid(connection, check=check):
        return None, "invalid"
    result = {
        "status": "unchanged",
        "corpus_hash": stored_digest,
        "semantic_inventory": index_inventory.semantic_inventory(connection),
        **index_inventory.counts(connection),
    }
    if check is not None:
        check()
    return result, "current"


def source_revision(
    root: Path,
    database: Path,
    *,
    check: Callable[[], None] | None = None,
) -> tuple[str, str]:
    """Capture one source revision without trusting filesystem timestamps."""
    if check is not None:
        check()
    root = root.resolve()
    git_fingerprint = worktree_fingerprint(root, check=check)
    if git_fingerprint is not None:
        if check is not None:
            check()
        return "worktree", git_fingerprint
    inventory = discover_source_files(root, check=check)
    relative_paths = [path.relative_to(root).as_posix() for path in inventory.paths]
    database.parent.mkdir(parents=True, exist_ok=True)
    with source_snapshot(
        root,
        relative_paths,
        cache_dir=database.parent,
        max_files=MAX_SOURCE_FILES,
        max_file_bytes=MAX_CODE_MAP_FILE_BYTES,
        max_total_bytes=MAX_SOURCE_BYTES,
        check=check,
    ) as snapshot:
        digest = corpus_hash(snapshot.root, snapshot.paths, check=check)
    if check is not None:
        check()
    return "corpus", digest


def is_current(
    root: Path,
    database: Path,
    *,
    check: Callable[[], None] | None = None,
    progress: Callable[[], int] | None = None,
) -> bool:
    """Return whether a complete database matches the current source corpus."""
    if check is not None:
        check()
    revision_kind, revision = source_revision(root, database, check=check)
    root = root.resolve()
    if revision_kind == "worktree":
        return (
            current(
                database,
                None,
                index_inventory.INDEX_VERSION,
                root,
                revision,
                check=check,
                progress=progress,
            )
            is not None
        )
    return (
        current(
            database,
            revision,
            index_inventory.INDEX_VERSION,
            root,
            None,
            check=check,
            progress=progress,
        )
        is not None
    )


def index_database(workspace: LocalWorkspace) -> Path:
    """Return the disposable, user-cache SQLite database for one worktree."""
    return workspace.cache_dir / "code-map.sqlite"


def _metadata(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def index_current(workspace: LocalWorkspace, database: Path) -> bool:
    """Check source/index freshness without rebuilding the database."""
    deadline = CURRENT_DEADLINE.get() or QueryDeadline()
    deadline.require_remaining()
    if not database.is_file():
        return False
    try:
        from . import code_map_verification

        current_result = code_map_verification.secure_index_current(
            workspace,
            check=deadline.require_remaining,
            progress=deadline.progress,
        )
        deadline.require_remaining()
        return current_result
    except sqlite3.Error:
        return False
    except OSError as error:
        raise LocalEvidenceUnavailableError("Unable to capture Code Map freshness") from error


def index_current_with_deadline(
    workspace: LocalWorkspace,
    database: Path,
    deadline: QueryDeadline,
    *,
    current: Callable[[LocalWorkspace, Path], bool] | None = None,
) -> bool:
    """Apply one public request budget to the selected freshness checker."""
    token = CURRENT_DEADLINE.set(deadline)
    try:
        return (current or index_current)(workspace, database)
    finally:
        CURRENT_DEADLINE.reset(token)


def freshness_unavailable_result(
    workspace: LocalWorkspace,
    *,
    operation: str,
    database: Path,
    error: LocalEvidenceUnavailableError,
    deadline: QueryDeadline,
) -> CodeMapStaleResult:
    """Return a typed read failure without queuing an unversioned refresh."""
    deadline.require_remaining()
    index_state: Literal["stale", "missing"] = "stale" if database.is_file() else "missing"
    return CodeMapStaleResult(
        workspace_id=workspace.workspace_id,
        index_state=index_state,
        index_fingerprint="",
        result_available=False,
        operation=operation,
        result={
            "status": "stale",
            "database_state": index_state,
            "freshness_status": "unavailable",
            "refresh_required": True,
        },
        refresh_warning_code=refresh_warning_code(error),
    )


def stale_index_diagnostic(
    workspace: LocalWorkspace,
    database: Path,
    *,
    request: QueryRequest,
) -> tuple[str, CodeMapIndexState, JsonDict]:
    """Return bounded stale-state evidence without creating or mutating the index."""
    deadline = request.deadline
    deadline.require_remaining()
    database_state: CodeMapIndexState = "missing"
    index_fingerprint = ""
    if database.is_file():
        database_state = "stale"
        try:
            from . import code_map_verification

            with code_map_verification.database_connection(workspace) as (connection, _generation):
                request.bind(connection)
                connection.set_progress_handler(deadline.progress, _QUERY_PROGRESS_OPCODES)
                try:
                    deadline.require_remaining()
                    if not index_inventory.canonical_schema_valid(connection):
                        deadline.require_remaining()
                        return (
                            "",
                            "invalid",
                            {
                                "status": "stale",
                                "database_state": "invalid",
                                "refresh_required": True,
                                "result_available": False,
                                "reason": "incompatible_schema",
                            },
                        )
                    deadline.require_remaining()
                    if _metadata(connection, "schema_version") != SCHEMA_VERSION:
                        return (
                            "",
                            "invalid",
                            {
                                "status": "stale",
                                "database_state": "invalid",
                                "refresh_required": True,
                                "result_available": False,
                                "reason": "incompatible_schema",
                            },
                        )
                    from .code_map import index_queries

                    status = as_json_dict(index_queries.status(connection))
                    deadline.require_remaining()
                finally:
                    connection.set_progress_handler(None, 0)
                    request.unbind(connection)
            index_fingerprint = str(status.get("corpus_hash") or "")
        except sqlite3.Error:
            if deadline.progress():
                raise LocalEvidenceQueryTimeoutError()
            database_state = "invalid"
    return (
        index_fingerprint,
        database_state,
        {
            "status": "stale",
            "database_state": database_state,
            "refresh_required": True,
        },
    )


def stale_index_state(index_state: CodeMapIndexState) -> Literal["stale", "missing", "invalid"]:
    if index_state == "stale":
        return "stale"
    if index_state == "missing":
        return "missing"
    if index_state == "invalid":
        return "invalid"
    raise LocalEvidenceInvalidArgumentError("Code Map current index cannot produce stale evidence")


def pending_result(
    workspace: LocalWorkspace,
    *,
    operation: str,
    queued: EnqueueResult,
    index_state: CodeMapIndexState,
    index_fingerprint: str,
    result_available: bool,
    result: JsonDict,
) -> CodeMapPendingResult:
    """Project one durable enqueue receipt into the public query response."""
    return CodeMapPendingResult(
        workspace_id=workspace.workspace_id,
        index_state=index_state,
        index_fingerprint=index_fingerprint,
        result_available=result_available,
        operation=operation,
        result=result,
        job_id=queued["job_id"],
        revision=queued["revision"],
        state=queued["state"],
    )


def refresh_warning_code(error: Exception) -> str:
    code = getattr(error, "code", None)
    if isinstance(code, str) and 1 <= len(code) <= 80 and code.isprintable():
        return code
    return "CODE_MAP_REFRESH_ENQUEUE_FAILED"


def try_enqueue_code_map_refresh(
    workspace: LocalWorkspace,
    *,
    force: bool,
    bypass_debounce: bool,
    enqueue_refresh: EnqueueCodeMapRefresh,
) -> tuple[EnqueueResult | None, str | None]:
    try:
        return enqueue_refresh(workspace, force=force, bypass_debounce=bypass_debounce), None
    except Exception as error:
        return None, refresh_warning_code(error)

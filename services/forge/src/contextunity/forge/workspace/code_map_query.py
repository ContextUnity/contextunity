"""Bounded Code Map read execution and stale-evidence projection."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal, Protocol

from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import EnqueueResult
from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_model import SCHEMA_VERSION, metadata

from .code_map_operations import execute_query, validate_query_parameters
from .code_map_response import as_json_dict, budget_code_map_result, validate_result_bounds
from .constants import MAX_QUERY_DEPTH, MAX_QUERY_LIMIT
from .contracts import (
    CodeMapIndexState,
    CodeMapPendingResult,
    CodeMapQueryResponse,
    CodeMapQueryResult,
    CodeMapStaleResult,
)
from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from .identity import LocalWorkspace


class EnqueueCodeMapRefresh(Protocol):
    """Write-owner callback injected by the public Code Map service."""

    def __call__(
        self, workspace: LocalWorkspace, *, force: bool, bypass_debounce: bool = False
    ) -> EnqueueResult: ...


def _index_database(workspace: LocalWorkspace) -> Path:
    """Return the disposable, user-cache SQLite database for one worktree."""
    return workspace.cache_dir / "code-map.sqlite"


def _index_current(workspace: LocalWorkspace, database: Path) -> bool:
    """Check source/index freshness without rebuilding the database."""
    if not database.is_file():
        return False
    try:
        return index_builder.is_current(workspace.root, database)
    except sqlite3.Error:
        return False
    except OSError as error:
        raise LocalEvidenceUnavailableError("Unable to capture Code Map freshness") from error


def _freshness_unavailable_result(
    workspace: LocalWorkspace,
    *,
    operation: str,
    database: Path,
    error: LocalEvidenceUnavailableError,
) -> CodeMapStaleResult:
    """Return a typed read failure without queuing an unversioned refresh."""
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
        refresh_warning_code=_refresh_warning_code(error),
    )


def enclosing_symbols(
    workspace: LocalWorkspace,
    coordinates: list[tuple[str, int, int]],
) -> tuple[CodeMapIndexState, str, list[JsonDict | None]]:
    """Resolve smallest exact current graph symbols enclosing source coordinates."""
    database = _index_database(workspace)
    if not _index_current(workspace, database):
        fingerprint, state, _diagnostic = _stale_index_diagnostic(database)
        return state, fingerprint, [None] * len(coordinates)
    uri = f"{database.resolve().as_uri()}?mode=ro"
    results: list[JsonDict | None] = []
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        fingerprint = metadata(connection, "corpus_hash") or ""
        for path, start_line, end_line in coordinates:
            row = connection.execute(
                "SELECT * FROM nodes WHERE path = ? "
                "AND coalesce(json_extract(details, '$.source_start_line'), line) <= ? "
                "AND end_line >= ? AND kind IN ('class', 'function', 'test') "
                "ORDER BY (end_line - "
                "coalesce(json_extract(details, '$.source_start_line'), line)), "
                "line DESC, id LIMIT 1",
                (path, start_line, end_line),
            ).fetchone()
            if row is None:
                results.append(None)
                continue
            kind = str(row["kind"])
            selector_kind = "function" if kind == "test" else kind
            results.append(
                {
                    "selector": f"{selector_kind}:{row['qualname']}",
                    "kind": kind,
                    "name": str(row["name"]),
                    "qualname": str(row["qualname"]),
                    "path": str(row["path"]),
                    "line": int(row["line"]),
                    "end_line": int(row["end_line"]),
                }
            )
    return "current", fingerprint, results


def _stale_index_diagnostic(database: Path) -> tuple[str, CodeMapIndexState, JsonDict]:
    """Return bounded stale-state evidence without creating or mutating the index."""
    database_state: CodeMapIndexState = "missing"
    index_fingerprint = ""
    if database.is_file():
        database_state = "stale"
        try:
            uri = f"{database.resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                if metadata(connection, "schema_version") != SCHEMA_VERSION:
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
                status = as_json_dict(index_queries.status(connection))
            index_fingerprint = str(status.get("corpus_hash") or "")
        except sqlite3.Error:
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


def _stale_index_state(index_state: CodeMapIndexState) -> Literal["stale", "missing", "invalid"]:
    """Reject an impossible current state before constructing a stale response."""
    if index_state == "stale":
        return "stale"
    if index_state == "missing":
        return "missing"
    if index_state == "invalid":
        return "invalid"
    raise LocalEvidenceInvalidArgumentError("Code Map current index cannot produce stale evidence")


def _pending_result(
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


def _refresh_warning_code(error: Exception) -> str:
    """Project an enqueue failure into a bounded, non-secret read warning."""
    code = getattr(error, "code", None)
    if isinstance(code, str) and 1 <= len(code) <= 80 and code.isprintable():
        return code
    return "CODE_MAP_REFRESH_ENQUEUE_FAILED"


def _try_enqueue_code_map_refresh(
    workspace: LocalWorkspace,
    *,
    force: bool,
    bypass_debounce: bool,
    enqueue_refresh: EnqueueCodeMapRefresh,
) -> tuple[EnqueueResult | None, str | None]:
    """Attempt derived-state maintenance without turning a read into a write failure."""
    try:
        return enqueue_refresh(workspace, force=force, bypass_debounce=bypass_debounce), None
    except Exception as error:
        return None, _refresh_warning_code(error)


def query_code_map(
    workspace: LocalWorkspace,
    *,
    operation: Literal[
        "analyze",
        "diff-impact",
        "doctor",
        "discover",
        "explain",
        "impact",
        "inspect",
        "neighbors",
        "overview",
        "path",
        "query",
        "slice",
        "unwired",
    ],
    selector: str | None,
    selector_to: str | None,
    depth: int | None,
    limit: int,
    direction: Literal["both", "in", "out"] | None,
    view: Literal["full", "paths-only", "summary"] | None,
    profile: Literal["runtime", "contract", "security", "config", "tests", "release"] | None,
    with_rationale: bool | None,
    refresh: Literal["auto", "force", "never"],
    enqueue_refresh: EnqueueCodeMapRefresh,
    query_text: str | None = None,
    match_mode: Literal["all", "any"] = "all",
    component: str | None = None,
    path_prefix: str | None = None,
    source_class: Literal["any", "production", "test"] | None = None,
    cursor: str | None = None,
    analysis_sql: str | None = None,
) -> CodeMapQueryResponse:
    """Return the best bounded local graph evidence while refreshing out of band."""
    if depth is not None and (depth < 1 or depth > MAX_QUERY_DEPTH):
        raise LocalEvidenceInvalidArgumentError(f"depth must be between 1 and {MAX_QUERY_DEPTH}")
    if limit < 1 or limit > MAX_QUERY_LIMIT:
        raise LocalEvidenceInvalidArgumentError(f"limit must be between 1 and {MAX_QUERY_LIMIT}")
    validate_query_parameters(
        operation=operation,
        selector=selector,
        selector_to=selector_to,
        depth=depth,
        direction=direction,
        view=view,
        profile=profile,
        with_rationale=with_rationale,
        query_text=query_text,
        match_mode=match_mode,
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        cursor=cursor,
        analysis_sql=analysis_sql,
    )
    effective_depth = (2 if operation == "inspect" else 3) if depth is None else depth
    effective_direction: Literal["both", "in", "out"] = direction or "both"
    effective_view: Literal["full", "paths-only", "summary"] = view or "summary"
    effective_profile = profile or ("release" if operation == "diff-impact" else "runtime")
    effective_rationale = bool(with_rationale)

    database = _index_database(workspace)
    try:
        index_current = _index_current(workspace, database)
    except LocalEvidenceUnavailableError as error:
        return _freshness_unavailable_result(
            workspace,
            operation=operation,
            database=database,
            error=error,
        )
    index_fingerprint = ""
    index_state: CodeMapIndexState = "current"
    stale_diagnostic: JsonDict = {}
    if not index_current:
        index_fingerprint, index_state, stale_diagnostic = _stale_index_diagnostic(database)

    queued: EnqueueResult | None = None
    refresh_warning_code: str | None = None
    if refresh == "force" or (refresh == "auto" and not index_current):
        queued, refresh_warning_code = _try_enqueue_code_map_refresh(
            workspace,
            force=refresh == "force",
            bypass_debounce=index_state in {"missing", "invalid"},
            enqueue_refresh=enqueue_refresh,
        )

    if index_state in {"missing", "invalid"}:
        if queued is not None:
            return _pending_result(
                workspace,
                operation=operation,
                queued=queued,
                index_state=index_state,
                index_fingerprint=index_fingerprint,
                result_available=False,
                result=stale_diagnostic,
            )
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state=_stale_index_state(index_state),
            index_fingerprint=index_fingerprint,
            result_available=False,
            operation=operation,
            result=stale_diagnostic,
            refresh_warning_code=refresh_warning_code,
        )

    try:
        with closing(sqlite3.connect(database)) as connection:
            with connection:
                raw_result = execute_query(
                    connection,
                    workspace,
                    operation=operation,
                    selector=selector,
                    selector_to=selector_to,
                    depth=effective_depth,
                    limit=limit,
                    direction=effective_direction,
                    view=effective_view,
                    profile=effective_profile,
                    with_rationale=effective_rationale,
                    query_text=query_text,
                    match_mode=match_mode,
                    component=component,
                    path_prefix=path_prefix,
                    source_class=source_class,
                    cursor=cursor,
                    analysis_sql=analysis_sql,
                )
                source_stale = operation == "inspect" and raw_result.get("refresh_required") is True
                if source_stale:
                    index_current = False
                    index_state = "stale"
                    if queued is None and refresh == "auto":
                        queued, refresh_warning_code = _try_enqueue_code_map_refresh(
                            workspace,
                            force=False,
                            bypass_debounce=False,
                            enqueue_refresh=enqueue_refresh,
                        )
                status = as_json_dict(index_queries.status(connection))
    except sqlite3.Error as error:
        index_state = "invalid"
        stale_diagnostic = {
            "status": "stale",
            "database_state": "invalid",
            "refresh_required": True,
        }
        if queued is None and refresh == "auto":
            queued, refresh_warning_code = _try_enqueue_code_map_refresh(
                workspace,
                force=False,
                bypass_debounce=True,
                enqueue_refresh=enqueue_refresh,
            )
        if queued is not None:
            return _pending_result(
                workspace,
                operation=operation,
                queued=queued,
                index_state=index_state,
                index_fingerprint=index_fingerprint,
                result_available=False,
                result=stale_diagnostic,
            )
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state="invalid",
            index_fingerprint=index_fingerprint,
            result_available=False,
            operation=operation,
            result=stale_diagnostic,
            refresh_warning_code=refresh_warning_code or _refresh_warning_code(error),
        )

    if operation != "inspect" and index_current:
        try:
            index_current = _index_current(workspace, database)
        except LocalEvidenceUnavailableError as error:
            return _freshness_unavailable_result(
                workspace,
                operation=operation,
                database=database,
                error=error,
            )
        if not index_current:
            index_state = "stale"
            if queued is None and refresh == "auto":
                queued, refresh_warning_code = _try_enqueue_code_map_refresh(
                    workspace,
                    force=False,
                    bypass_debounce=False,
                    enqueue_refresh=enqueue_refresh,
                )

    validate_result_bounds(raw_result, limit=limit)
    result = budget_code_map_result(raw_result, item_limit=limit)
    index_fingerprint = str(status.get("corpus_hash") or index_fingerprint)
    if queued is not None:
        return _pending_result(
            workspace,
            operation=operation,
            queued=queued,
            index_state=index_state,
            index_fingerprint=index_fingerprint,
            result_available=True,
            result=result,
        )
    if not index_current:
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state="stale",
            index_fingerprint=index_fingerprint,
            result_available=True,
            operation=operation,
            result=result,
            refresh_warning_code=refresh_warning_code,
        )
    return CodeMapQueryResult(
        workspace_id=workspace.workspace_id,
        index_fingerprint=str(status.get("corpus_hash") or ""),
        refreshed=False,
        operation=operation,
        result=result,
        refresh_warning_code=refresh_warning_code,
    )


__all__ = ["EnqueueCodeMapRefresh", "query_code_map"]

"""Typed durable Code Map refresh job and exact-revision publication guard."""

from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
import threading
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

from contextunity.core.logging import get_contextunit_logger
from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, ClaimedJob
from contextunity.forge.jobs.errors import ForgeJobHandlerError, ForgeJobNotFoundError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract
from contextunity.forge.workspace.identity import LocalWorkspace, workspace_lock

from . import index_builder
from .index_builder import CodeMapSourceChangedError
from .index_model import (
    SCHEMA_VERSION,
    corpus_hash,
    discover_source_files,
    index_version,
    worktree_fingerprint,
)

logger = get_contextunit_logger(__name__)


class _PublicationSuperseded(Exception):
    """Internal signal that the durable successor now owns publication."""

    def __init__(self, revision: str) -> None:
        self.revision = revision


class _PublicationCancelled(Exception):
    """Internal signal that a cancelled handler must leave no durable effect."""


def _current_corpus_hash(root: Path) -> str:
    inventory = discover_source_files(root)
    return corpus_hash(root, inventory.paths)


def _database_metadata(path: Path, key: str) -> str | None:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
        row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row is not None else None


_REQUIRED_CODE_MAP_OBJECTS = {
    ("table", "metadata"),
    ("table", "files"),
    ("table", "file_extractions"),
    ("table", "nodes"),
    ("table", "edges"),
    ("table", "errors"),
    ("table", "resolution_coverage"),
    ("table", "node_search"),
    ("view", "edge_relations"),
    ("index", "nodes_name"),
    ("index", "nodes_qualname"),
    ("index", "nodes_kind"),
    ("index", "edges_kind"),
    ("index", "edges_src_node_id"),
    ("index", "edges_dst_node_id"),
}

# index_schema is outside this publisher's write set.  This is the stable table
# contract consumed by index_cache.load(), including SQLite's table_info flags.
_FILE_EXTRACTIONS_ROW_SHAPE = (
    ("path", "TEXT", 0, 1),
    ("source_digest", "TEXT", 1, 0),
    ("language", "TEXT", 1, 0),
    ("extraction_version", "TEXT", 1, 0),
    ("schema_version", "TEXT", 1, 0),
    ("tool_version", "TEXT", 1, 0),
    ("payload_format", "TEXT", 1, 0),
    ("payload_version", "TEXT", 1, 0),
    ("payload", "BLOB", 1, 0),
    ("payload_digest", "TEXT", 1, 0),
    ("payload_bytes", "INTEGER", 1, 0),
    ("canonical_digest", "TEXT", 1, 0),
    ("canonical_bytes", "INTEGER", 1, 0),
)


def _has_canonical_file_extractions_schema(connection: sqlite3.Connection) -> bool:
    """Require the staged cache table shape consumed by the canonical reader."""
    shape = tuple(
        (str(row[1]), str(row[2]), int(row[3]), int(row[5]))
        for row in connection.execute("PRAGMA table_info(file_extractions)")
    )
    return shape == _FILE_EXTRACTIONS_ROW_SHAPE


def _fsync_file(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _durably_unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    _fsync_directory(path.parent)


def _restore_backup(backup: Path, target: Path) -> None:
    """Retain the last good artifact until its restoration is durable."""
    restore = target.with_name(f".{target.name}.rollback")
    _durably_unlink(restore)
    os.link(backup, restore)
    _fsync_directory(target.parent)
    restore.replace(target)
    _fsync_file(target)
    _fsync_directory(target.parent)
    _durably_unlink(backup)


def _terminal_cleanup(path: Path) -> None:
    try:
        _durably_unlink(path)
    except OSError:
        logger.warning("Deferred terminal Code Map artifact cleanup: %s", path.name)


def reconcile_terminal_code_map_artifacts(
    workspace: LocalWorkspace,
    repository: ForgeJobRepository,
) -> None:
    """Remove disposable artifacts whose owning job can no longer resume."""
    with workspace_lock(workspace):
        candidates = tuple(workspace.cache_dir.glob(".code-map.*.sqlite"))
        for candidate in candidates:
            job_id = candidate.name.removeprefix(".code-map.").split(".", 1)[0]
            try:
                status = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
            except ForgeJobNotFoundError:
                status = None
            state = status.get("state") if status else None
            if state in {"queued", "running"}:
                continue
            _terminal_cleanup(candidate)


def _validate_staged_code_map(
    connection: sqlite3.Connection,
    *,
    root: Path,
    build_result: Mapping[str, object],
) -> None:
    integrity = connection.execute("PRAGMA integrity_check").fetchone()
    if integrity is None or str(integrity[0]).lower() != "ok":
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    objects = {
        (str(row[0]), str(row[1]))
        for row in connection.execute(
            "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view', 'index')"
        )
    }
    if not _REQUIRED_CODE_MAP_OBJECTS.issubset(objects):
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    if not _has_canonical_file_extractions_schema(connection):
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    staged_metadata = {
        str(row[0]): str(row[1]) for row in connection.execute("SELECT key, value FROM metadata")
    }
    expected = {
        "schema_version": SCHEMA_VERSION,
        "index_version": index_version(),
        "root": str(root),
        "worktree_fingerprint": worktree_fingerprint(root) or "",
        "corpus_hash": str(build_result.get("corpus_hash", "")),
    }
    expected_inventory = build_result.get("expected_semantic_inventory")
    if (
        not expected["corpus_hash"]
        or any(staged_metadata.get(key) != value for key, value in expected.items())
        or _current_corpus_hash(root) != expected["corpus_hash"]
        or expected_inventory != index_builder.semantic_inventory(connection)
    ):
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)


def _build_code_map(
    root: Path,
    database: Path,
    *,
    reuse_database: Path | None = None,
    build: Callable[..., Mapping[str, object]] | None = None,
) -> Mapping[str, object]:
    """Route every disposable build through one canonical publisher seam."""
    if build is None:
        return index_builder.build(
            root,
            database,
            force=True,
            reuse_database=reuse_database,
        )
    return build(root, database, force=True, reuse_database=reuse_database)


def build_validate_and_publish_code_map(
    root: Path,
    temporary: Path,
    target: Path,
    *,
    build: Callable[..., Mapping[str, object]] | None = None,
    claim_guard: Callable[[], None],
    publish: Callable[[str], None] | None = None,
) -> str:
    """Build a disposable database and publish it only after validation and fencing."""
    _durably_unlink(temporary)
    try:
        from contextunity.forge.config import get_config

        reuse_database = target if get_config().code_map_cache_reuse_enabled else None
        result = _build_code_map(
            root,
            temporary,
            reuse_database=reuse_database,
            build=build,
        )
        result_code = str(result.get("status", "rebuilt"))
        if result_code not in {"rebuilt", "unchanged"}:
            raise ForgeJobHandlerError("invalid_build_result", retryable=False)
        try:
            with sqlite3.connect(f"file:{temporary}?mode=rw", uri=True) as connection:
                _validate_staged_code_map(connection, root=root, build_result=result)
        except sqlite3.DatabaseError as error:
            raise ForgeJobHandlerError("invalid_code_map", retryable=False) from error
        claim_guard()
        _fsync_file(temporary)
        if publish is None:
            temporary.replace(target)
            _fsync_directory(target.parent)
        else:
            publish(result_code)
        return result_code
    except BaseException:
        _durably_unlink(temporary)
        raise


def desired_code_map_revision(root: Path) -> str:
    """Return the requested source+parser revision without a full scan on Git worktrees."""
    source = worktree_fingerprint(root)
    if source is None:
        inventory = discover_source_files(root)
        source = corpus_hash(root, inventory.paths)
    return hashlib.sha256(f"{source}\0{index_version()}".encode()).hexdigest()


def _requested_revision(claim: ClaimedJob) -> tuple[str, bool]:
    """Decode the closed normal/forced refresh payload contract."""
    payload = claim["payload"]
    if not payload:
        return claim["revision"], False
    if set(payload) != {"force", "desired_revision"}:
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    force = payload["force"]
    desired_revision = payload["desired_revision"]
    if force is not True or not isinstance(desired_revision, str) or not desired_revision:
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    if not claim["revision"].startswith(f"{desired_revision}:force:"):
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    return desired_revision, True


def _successor_request(revision: str, *, force: bool) -> tuple[str, JsonDict]:
    if not force:
        return revision, {}
    return (
        f"{revision}:force:{uuid.uuid4().hex}",
        {"force": True, "desired_revision": revision},
    )


def register_code_map_refresh_job(
    registry: ForgeJobRegistry,
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
) -> None:
    """Register one workspace-bound Code Map handler in the supervisor registry."""

    async def handle(claim: ClaimedJob) -> None:
        require_local_mcp_write_contract()
        requested_revision, force = _requested_revision(claim)

        successor_policy = EnqueuePolicy.for_recovery_continuation()
        target = workspace.cache_dir / "code-map.sqlite"
        temporary = workspace.cache_dir / f".code-map.{claim['job_id']}.{uuid.uuid4().hex}.sqlite"
        backup = workspace.cache_dir / f".code-map.{claim['job_id']}.previous.sqlite"
        cancelled = threading.Event()
        publication_lock = threading.Lock()

        def cancel_publication() -> None:
            # Serialize cancellation with all durable publication transitions so
            # the handler cannot return while an executor effect can still begin.
            cancelled.set()
            with publication_lock:
                pass

        def build_and_publish() -> str | None:
            with workspace_lock(workspace):
                if cancelled.is_set():
                    return None
                repository.assert_claim_active(claim)
                with publication_lock:
                    if cancelled.is_set():
                        return None
                    for abandoned in workspace.cache_dir.glob(
                        f".code-map.{claim['job_id']}.*.sqlite"
                    ):
                        if abandoned == backup:
                            continue
                        _durably_unlink(abandoned)
                    if backup.exists():
                        _restore_backup(backup, target)
                current = desired_code_map_revision(workspace.root)
                if current != requested_revision:
                    successor_revision, successor_payload = _successor_request(current, force=force)
                    with publication_lock:
                        if cancelled.is_set():
                            return None
                        repository.replace_with_successor(
                            claim,
                            revision=successor_revision,
                            payload=successor_payload,
                            policy=successor_policy,
                        )
                    return None
                if cancelled.is_set():
                    return None

                if (
                    claim["attempt"] > 1
                    and target.is_file()
                    and index_builder.is_current(workspace.root, target)
                ):
                    reference = workspace.cache_dir / (
                        f".code-map.{claim['job_id']}.{uuid.uuid4().hex}.reference.sqlite"
                    )
                    try:
                        reference_result = _build_code_map(workspace.root, reference)
                        with sqlite3.connect(f"file:{target}?mode=rw", uri=True) as connection:
                            _validate_staged_code_map(
                                connection,
                                root=workspace.root,
                                build_result=reference_result,
                            )
                    except (sqlite3.DatabaseError, ForgeJobHandlerError):
                        pass
                    else:
                        with publication_lock:
                            if cancelled.is_set():
                                return None
                            repository.complete_with_fenced_effect(
                                claim,
                                result_code="recovered_current",
                                effect=lambda: None,
                                rollback=lambda: None,
                            )
                        return None
                    finally:
                        _terminal_cleanup(reference)

                def publish_guard() -> None:
                    if cancelled.is_set():
                        raise _PublicationCancelled()
                    repository.assert_claim_active(claim)
                    locked_revision = desired_code_map_revision(workspace.root)
                    if locked_revision != requested_revision:
                        raise _PublicationSuperseded(locked_revision)

                def publish_current(result_code: str) -> None:
                    with publication_lock:
                        if cancelled.is_set():
                            raise _PublicationCancelled()
                        _terminal_cleanup(backup)
                        prior_linked = False
                        published = False

                        def effect() -> None:
                            nonlocal prior_linked, published
                            # This executes under the receipt fence, after the earlier
                            # pre-publication check and immediately before replacement.
                            if cancelled.is_set():
                                raise _PublicationCancelled()
                            current_revision = desired_code_map_revision(workspace.root)
                            if current_revision != requested_revision:
                                raise _PublicationSuperseded(current_revision)
                            staged_corpus_hash = _database_metadata(temporary, "corpus_hash")
                            if (
                                staged_corpus_hash is None
                                or _current_corpus_hash(workspace.root) != staged_corpus_hash
                            ):
                                raise CodeMapSourceChangedError(
                                    "Code Map snapshot no longer matches source corpus"
                                )
                            if target.exists():
                                # Keep the last readable generation reachable while
                                # os.replace atomically swaps in the staged database.
                                os.link(target, backup)
                                prior_linked = True
                                _fsync_directory(target.parent)
                            temporary.replace(target)
                            published = True
                            _fsync_directory(target.parent)
                            if cancelled.is_set():
                                raise _PublicationCancelled()
                            # workspace_lock serializes cache publishers, not source
                            # writers. Reject and restore a generation when source
                            # drift lands in the physical-replacement window.
                            current_revision = desired_code_map_revision(workspace.root)
                            if current_revision != requested_revision:
                                raise _PublicationSuperseded(current_revision)
                            if _current_corpus_hash(workspace.root) != staged_corpus_hash:
                                raise CodeMapSourceChangedError(
                                    "Code Map source corpus changed during publication"
                                )
                            if cancelled.is_set():
                                raise _PublicationCancelled()

                        def rollback() -> None:
                            if prior_linked and backup.exists():
                                _restore_backup(backup, target)
                            elif published:
                                _durably_unlink(target)

                        repository.complete_with_fenced_effect(
                            claim,
                            result_code=result_code,
                            effect=effect,
                            rollback=rollback,
                        )
                        _terminal_cleanup(backup)

                try:
                    build_validate_and_publish_code_map(
                        workspace.root,
                        temporary,
                        target,
                        claim_guard=publish_guard,
                        publish=publish_current,
                    )
                    return None
                except _PublicationSuperseded as superseded:
                    successor_revision, successor_payload = _successor_request(
                        superseded.revision, force=force
                    )
                    with publication_lock:
                        if cancelled.is_set():
                            return None
                        repository.replace_with_successor(
                            claim,
                            revision=successor_revision,
                            payload=successor_payload,
                            policy=successor_policy,
                        )
                    return None
                except CodeMapSourceChangedError:
                    current = desired_code_map_revision(workspace.root)
                    successor_revision, successor_payload = _successor_request(current, force=force)
                    with publication_lock:
                        if cancelled.is_set():
                            return None
                        repository.replace_with_successor(
                            claim,
                            revision=successor_revision,
                            payload=successor_payload,
                            policy=successor_policy,
                        )
                    return None
                except _PublicationCancelled:
                    return None

        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, build_and_publish)
        deferred_cleanup = False
        try:
            try:
                result_code = await asyncio.shield(future)
            except asyncio.CancelledError:
                cancel_task = asyncio.create_task(asyncio.to_thread(cancel_publication))
                while not cancel_task.done():
                    try:
                        await asyncio.shield(cancel_task)
                    except asyncio.CancelledError:
                        continue
                cancel_task.result()
                deferred_cleanup = True

                def cleanup_after_build(_future: asyncio.Future[str | None]) -> None:
                    _durably_unlink(temporary)

                future.add_done_callback(cleanup_after_build)
                raise
            except ForgeJobHandlerError as error:
                repository.fail(claim, error_code=error.error_code, retryable=error.retryable)
                return
            except Exception:
                repository.fail(claim, error_code="build_failed", retryable=True)
                return
            if result_code is not None:
                repository.complete(claim, result_code=result_code)
        finally:
            if not deferred_cleanup:
                _durably_unlink(temporary)

    registry.register(CODE_MAP_REFRESH_KIND, handle)


__all__ = [
    "build_validate_and_publish_code_map",
    "desired_code_map_revision",
    "reconcile_terminal_code_map_artifacts",
    "register_code_map_refresh_job",
]

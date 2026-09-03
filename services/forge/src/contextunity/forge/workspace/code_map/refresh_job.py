"""Typed durable Code Map refresh job and exact-revision publication guard."""

from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
import threading
import uuid
from contextlib import closing
from pathlib import Path

from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, ClaimedJob, EnqueueResult
from contextunity.forge.jobs.errors import ForgeJobHandlerError, ForgeJobNotFoundError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract
from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError
from contextunity.forge.workspace.identity import LocalWorkspace, workspace_lock

from .. import code_map_currentness
from . import code_map_publication, index_build, index_inventory
from .code_map_publication import build_validate_and_publish_code_map
from .index_build import CodeMapSourceChangedError
from .index_model import corpus_hash, discover_source_files, worktree_fingerprint

index_builder = index_build


class _PublicationSuperseded(Exception):
    """Internal signal that the durable successor now owns publication."""

    def __init__(self, revision: str) -> None:
        self.revision = revision


class _PublicationCancelled(Exception):
    """Internal signal that a cancelled handler must leave no durable effect."""


def reconcile_terminal_code_map_artifacts(
    workspace: LocalWorkspace,
    repository: ForgeJobRepository,
) -> None:
    """Remove disposable artifacts whose owning job can no longer resume."""
    with workspace_lock(workspace):
        for candidate in code_map_publication.refresh_artifacts(workspace.cache_dir):
            job_id = candidate.name.removeprefix(".code-map.").split(".", 1)[0]
            try:
                status = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
            except ForgeJobNotFoundError:
                status = None
            state = status.get("state") if status else None
            if state in {"queued", "running"}:
                continue
            code_map_publication.terminal_cleanup(candidate)


def desired_code_map_revision(root: Path) -> str:
    """Return the requested source+parser revision without a full scan on Git worktrees."""
    source = worktree_fingerprint(root)
    if source is None:
        inventory = discover_source_files(root)
        source = corpus_hash(root, inventory.paths)
    return hashlib.sha256(f"{source}\0{index_inventory.INDEX_VERSION}".encode()).hexdigest()


def enqueue_code_map_refresh(
    workspace: LocalWorkspace,
    *,
    force: bool = False,
    bypass_debounce: bool = False,
) -> EnqueueResult:
    """Queue one workspace refresh without importing the public Code Map service."""
    require_local_mcp_write_contract()
    desired_revision = desired_code_map_revision(workspace.root)
    revision = f"{desired_revision}:force:{uuid.uuid4().hex}" if force else desired_revision
    payload: JsonDict = {"force": True, "desired_revision": desired_revision} if force else {}
    from contextunity.forge.config import get_config
    from contextunity.forge.jobs.runtime import open_job_repository

    config = get_config()
    return open_job_repository(workspace).enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload=payload,
        policy=EnqueuePolicy(
            quiet_delay_seconds=config.code_map_refresh_quiet_delay_ms / 1000.0,
            max_delay_seconds=config.code_map_refresh_max_delay_ms / 1000.0,
            bypass_debounce=force or bypass_debounce,
        ),
    )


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
                    for abandoned in code_map_publication.refresh_artifacts(
                        workspace.cache_dir, job_id=claim["job_id"]
                    ):
                        if abandoned == backup:
                            continue
                        code_map_publication.durably_unlink(abandoned)
                current = desired_code_map_revision(workspace.root)
                if current != requested_revision:
                    successor_revision, successor_payload = _successor_request(current, force=force)
                    with publication_lock:
                        if cancelled.is_set():
                            return None
                        if backup.exists():
                            code_map_publication.restore_backup(backup, target)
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
                    and code_map_currentness.is_current(workspace.root, target)
                ):
                    reference = workspace.cache_dir / (
                        f".code-map.{claim['job_id']}.{uuid.uuid4().hex}.reference.sqlite"
                    )
                    try:
                        reference_result = code_map_publication.build_code_map(
                            workspace.root, reference
                        )
                        with (
                            closing(
                                sqlite3.connect(f"file:{target}?mode=rw", uri=True)
                            ) as connection,
                            connection,
                        ):
                            code_map_publication.validate_staged_code_map(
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
                        code_map_publication.terminal_cleanup(reference)

                if backup.exists():
                    with publication_lock:
                        if cancelled.is_set():
                            return None
                        if backup.exists():
                            code_map_publication.restore_backup(backup, target)

                def publish_guard() -> None:
                    require_local_mcp_write_contract()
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
                        code_map_publication.terminal_cleanup(backup)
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
                            staged_corpus_hash = code_map_publication.database_metadata(
                                temporary, "corpus_hash"
                            )
                            if (
                                staged_corpus_hash is None
                                or code_map_publication.current_corpus_hash(workspace.root)
                                != staged_corpus_hash
                            ):
                                raise CodeMapSourceChangedError(
                                    "Code Map snapshot no longer matches source corpus"
                                )
                            require_local_mcp_write_contract()
                            if target.exists():
                                # Keep the last readable generation reachable while
                                # os.replace atomically swaps in the staged database.
                                os.link(target, backup)
                                prior_linked = True
                                code_map_publication.fsync_directory(target.parent)
                            require_local_mcp_write_contract()
                            temporary.replace(target)
                            published = True
                            code_map_publication.fsync_directory(target.parent)
                            if cancelled.is_set():
                                raise _PublicationCancelled()
                            # workspace_lock serializes cache publishers, not source
                            # writers. Reject and restore a generation when source
                            # drift lands in the physical-replacement window.
                            current_revision = desired_code_map_revision(workspace.root)
                            if current_revision != requested_revision:
                                raise _PublicationSuperseded(current_revision)
                            if (
                                code_map_publication.current_corpus_hash(workspace.root)
                                != staged_corpus_hash
                            ):
                                raise CodeMapSourceChangedError(
                                    "Code Map source corpus changed during publication"
                                )
                            if cancelled.is_set():
                                raise _PublicationCancelled()

                        def rollback() -> None:
                            if prior_linked and backup.exists():
                                code_map_publication.restore_backup(backup, target)
                            elif published:
                                code_map_publication.durably_unlink(target)

                        repository.complete_with_fenced_effect(
                            claim,
                            result_code=result_code,
                            effect=effect,
                            rollback=rollback,
                        )
                        code_map_publication.terminal_cleanup(backup)

                try:
                    code_map_publication.build_validate_and_publish_code_map(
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
                    code_map_publication.durably_unlink(temporary)

                future.add_done_callback(cleanup_after_build)
                raise
            except ForgeJobHandlerError as error:
                repository.fail(claim, error_code=error.error_code, retryable=error.retryable)
                return
            except sqlite3.DatabaseError:
                repository.fail(claim, error_code="code_map_storage_invalid", retryable=True)
                return
            except (OSError, ValueError, LocalEvidenceInvariantError):
                repository.fail(claim, error_code="code_map_storage_invalid", retryable=False)
                return
            except Exception:
                repository.fail(claim, error_code="build_failed", retryable=True)
                return
            if result_code is not None:
                repository.complete(claim, result_code=result_code)
        finally:
            if not deferred_cleanup:
                code_map_publication.durably_unlink(temporary)

    registry.register(CODE_MAP_REFRESH_KIND, handle)


__all__ = [
    "build_validate_and_publish_code_map",
    "desired_code_map_revision",
    "enqueue_code_map_refresh",
    "reconcile_terminal_code_map_artifacts",
    "register_code_map_refresh_job",
]

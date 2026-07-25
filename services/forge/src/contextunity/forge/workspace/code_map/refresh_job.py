"""Typed durable Code Map refresh job and exact-revision publication guard."""

from __future__ import annotations

import asyncio
import hashlib
import threading
import uuid
from pathlib import Path

from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, ClaimedJob
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract
from contextunity.forge.workspace.identity import LocalWorkspace, workspace_lock

from . import index_builder
from .index_model import corpus_hash, discover_source_files, index_version, worktree_fingerprint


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
        target = workspace.cache_dir / "code-map.sqlite"
        temporary = workspace.cache_dir / f".code-map.{claim['job_id']}.{uuid.uuid4().hex}.sqlite"
        cancelled = threading.Event()

        def build_and_publish() -> str | None:
            with workspace_lock(workspace):
                if cancelled.is_set():
                    return None
                repository.assert_claim_active(claim)
                current = desired_code_map_revision(workspace.root)
                if current != requested_revision:
                    successor_revision, successor_payload = _successor_request(current, force=force)
                    repository.replace_with_successor(
                        claim, revision=successor_revision, payload=successor_payload
                    )
                    return None
                result = index_builder.build(workspace.root, temporary, force=True)
                result_code = str(result.get("status", "rebuilt"))
                if result_code not in {"rebuilt", "unchanged"}:
                    raise ForgeJobHandlerError("invalid_build_result", retryable=False)
                if cancelled.is_set():
                    return None
                repository.assert_claim_active(claim)
                locked_revision = desired_code_map_revision(workspace.root)
                if locked_revision != requested_revision:
                    successor_revision, successor_payload = _successor_request(
                        locked_revision, force=force
                    )
                    repository.replace_with_successor(
                        claim, revision=successor_revision, payload=successor_payload
                    )
                    return None
                temporary.replace(target)
                return result_code

        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, build_and_publish)
        deferred_cleanup = False
        try:
            try:
                result_code = await asyncio.shield(future)
            except asyncio.CancelledError:
                cancelled.set()
                deferred_cleanup = True

                def cleanup_after_build(_future: asyncio.Future[str | None]) -> None:
                    temporary.unlink(missing_ok=True)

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
                temporary.unlink(missing_ok=True)

    registry.register(CODE_MAP_REFRESH_KIND, handle)


__all__ = ["desired_code_map_revision", "register_code_map_refresh_job"]

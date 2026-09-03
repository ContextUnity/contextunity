"""Application service for list, initialize, purge, and diff worktree actions."""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from contextunity.forge.config import get_config
from contextunity.forge.jobs.errors import ForgeJobCapacityError, ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.jobs.workspace_purge import (
    PURGE_TOTAL_DEADLINE_SECONDS,
    AdmittedOrphanWorkspace,
    discover_workspace_purge_finalization,
    finalize_workspace_purge,
    register_workspace_purge_job,
    resume_workspace_purge_finalization,
)
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract

from . import code_map_query as _code_map_query
from . import runtime as _runtime
from . import snapshot_diff as _snapshot_diff
from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from .identity import (
    CommonDirectoryIdentity,
    DiscoveredWorkspace,
    discover_workspaces,
    resolve_workspace_root,
    workspace_cache_parent,
)
from .purge_admission import acquire_purge_worker_fence, open_tracked_purge_repository
from .purge_target import admit_orphan_target, revalidate_orphan_target
from .workspace_manifest import workspace_from_manifest
from .worktree_contracts import (
    LocalWorkspace,
    WorktreeDiffResponse,
    WorktreeEntry,
    WorktreeInitResponse,
    WorktreeListResponse,
    WorktreePurgeResponse,
    WorktreeRequest,
    WorktreeResponse,
    WorktreeStore,
)


def _cache_root() -> Path:
    config = get_config()
    return Path(getattr(config, "workspace_cache_root", config.local_evidence_cache_root))


def _workspace() -> LocalWorkspace:
    return _runtime.workspace_for_config(get_config())


def _worktree_entry(record: DiscoveredWorkspace) -> WorktreeEntry:
    if record.cache_dir is None:
        return WorktreeEntry(
            workspace_id=record.workspace_id,
            root=str(record.root),
            state="uninitialized",
            jobs_store_present=False,
            code_map=WorktreeStore(present=False),
        )
    workspace = workspace_from_manifest(_cache_root(), record.workspace_id)
    jobs = workspace.cache_dir / "forge-jobs.sqlite3"
    jobs_present = not jobs.is_symlink() and jobs.is_file()

    present, corpus_hash, index_version = _snapshot_diff.snapshot_store(
        workspace,
        require_current=record.state == "active",
        check=_code_map_query.require_workspace_request_remaining,
    )
    return WorktreeEntry(
        workspace_id=record.workspace_id,
        root=str(record.root),
        state=record.state,
        jobs_store_present=jobs_present,
        code_map=WorktreeStore(
            present=present,
            corpus_hash=corpus_hash,
            index_version=index_version,
        ),
    )


def _discovered_worktrees() -> tuple[DiscoveredWorkspace, ...]:
    current = _workspace()
    return discover_workspaces(current, cache_root=_cache_root())


def _purge_target(record: DiscoveredWorkspace) -> AdmittedOrphanWorkspace:
    return admit_orphan_target(record, current=_workspace(), cache_root=_cache_root())


def _revalidate_orphan_target(target: AdmittedOrphanWorkspace) -> None:
    revalidate_orphan_target(target, current=_workspace(), records=_discovered_worktrees)


def _purge_effect_guard() -> None:
    """Turn the current MCP request lifecycle into a retryable purge effect fence."""
    if _code_map_query.workspace_request_cancelled():
        raise ForgeJobHandlerError("workspace_purge_request_interrupted", retryable=True)
    try:
        _code_map_query.require_workspace_request_remaining()
    except Exception as error:
        raise ForgeJobHandlerError("workspace_purge_request_interrupted", retryable=True) from error
    require_local_mcp_write_contract()


def _finalize_workspace_purge(
    target: AdmittedOrphanWorkspace, *, job_id: str, revalidate: Callable[[], None]
) -> None:
    """Move a terminal cache into its owner-bound tombstone before cleanup."""
    try:
        revalidate()
        finalize_workspace_purge(
            target,
            cache_parent=workspace_cache_parent(_cache_root()),
            job_id=job_id,
            cleanup_guard=_purge_effect_guard,
            revalidate=revalidate,
            deadline=time.monotonic() + PURGE_TOTAL_DEADLINE_SECONDS,
            cancelled=_code_map_query.workspace_request_cancelled,
        )
    except ForgeJobHandlerError as error:
        if error.retryable:
            raise LocalEvidenceUnavailableError("purge cleanup is retryable") from error
        raise LocalEvidenceInvalidArgumentError("purge cleanup did not complete") from error


def _purge_workspace(workspace_id: str) -> WorktreePurgeResponse:
    """Run one target-store admitted purge without caller-workspace completion state."""
    _purge_effect_guard()
    recovery = discover_workspace_purge_finalization(
        workspace_cache_parent(_cache_root()), workspace_id
    )
    if recovery is not None:
        recovery_fence = acquire_purge_worker_fence(
            workspace_cache_parent(_cache_root()) / recovery["tombstone"]
        )
        recovered = False
        try:
            resume_workspace_purge_finalization(
                recovery,
                cache_parent=workspace_cache_parent(_cache_root()),
                cleanup_guard=_purge_effect_guard,
                deadline=time.monotonic() + PURGE_TOTAL_DEADLINE_SECONDS,
                cancelled=_code_map_query.workspace_request_cancelled,
            )
            recovered = True
        except ForgeJobHandlerError as error:
            if error.retryable:
                raise LocalEvidenceUnavailableError("purge cleanup is retryable") from error
            raise LocalEvidenceInvalidArgumentError("purge cleanup did not complete") from error
        finally:
            if not recovered:
                recovery_fence.discard()
            recovery_fence.release()
        return WorktreePurgeResponse(
            workspace_id=recovery["workspace_id"], job_id=recovery["job_id"] or ""
        )
    records = _discovered_worktrees()
    record = next((item for item in records if item.workspace_id == workspace_id), None)
    if record is None:
        raise LocalEvidenceInvalidArgumentError("purge requires an initialized workspace identity")
    if record.cache_dir is None:
        raise LocalEvidenceInvalidArgumentError("purge requires an initialized workspace identity")
    cache_before_fence = record.cache_dir.stat(follow_symlinks=False)
    worker_fence = acquire_purge_worker_fence(record.cache_dir)
    completed = False
    try:
        if worker_fence.directory_identity != (
            cache_before_fence.st_dev,
            cache_before_fence.st_ino,
        ):
            raise LocalEvidenceInvalidArgumentError("purge target cache was replaced")
        worker_fence.assert_directory(record.cache_dir)
        records = _discovered_worktrees()
        record = next((item for item in records if item.workspace_id == workspace_id), None)
        if record is None:
            raise LocalEvidenceInvalidArgumentError(
                "purge requires an initialized workspace identity"
            )
        target = _purge_target(record)
        target["fenced_cache_dir"] = str(worker_fence.directory_path)
        target["fenced_cache_fd"] = worker_fence.directory_fd

        def revalidate_target() -> None:
            try:
                worker_fence.assert_directory(Path(target["cache_dir"]))
            except OSError as error:
                raise LocalEvidenceInvalidArgumentError(
                    "purge target cache was replaced"
                ) from error
            _revalidate_orphan_target(target)

        def revalidate_orphan(_target: AdmittedOrphanWorkspace) -> None:
            revalidate_target()

        revalidate_target()
        _purge_effect_guard()
        target_workspace = LocalWorkspace(
            root=Path(target["root"]),
            workspace_root=Path(target["root"]).parent,
            cache_dir=Path(target["fenced_cache_dir"]),
            workspace_id=target["workspace_id"],
            common_dir=Path(target["common_dir"]),
            common_dir_identity=CommonDirectoryIdentity(
                path=Path(target["common_dir"]),
                device=target["common_dir_device"],
                inode=target["common_dir_inode"],
            ),
            instance_token=target["instance_token"],
        )
        repository = open_tracked_purge_repository(
            target_workspace,
            expected_cache_identity=worker_fence.directory_identity,
            directory_fd=worker_fence.directory_fd,
        )
        revalidate_target()
        revision = hashlib.sha256(
            (
                f"{target['workspace_id']}\0{target['root']}\0{target['common_dir']}\0"
                f"{target['common_dir_device']}\0{target['common_dir_inode']}\0"
                f"{target.get('cache_dir_device')}\0{target.get('cache_dir_inode')}"
            ).encode()
        ).hexdigest()
        try:
            admission = repository.admit_workspace_purge(
                workspace_id=target["workspace_id"],
                revision=revision,
                instance_token=target["instance_token"],
            )
        except ForgeJobCapacityError as error:
            raise LocalEvidenceUnavailableError(
                "purge waits for the target workspace's active job"
            ) from error
        registry = ForgeJobRegistry()
        register_workspace_purge_job(
            registry,
            repository,
            target=target,
            revalidate_orphan=revalidate_orphan,
            write_guard=_purge_effect_guard,
            cancelled=_code_map_query.workspace_request_cancelled,
        )
        asyncio.run(
            run_forge_job_once(
                repository,
                target["workspace_id"],
                registry,
                owner="forge-mcp-purge",
                job_id=admission["job_id"],
                effect_guard=_purge_effect_guard,
            )
        )
        status = repository.status(workspace_id=target["workspace_id"], job_id=admission["job_id"])
        if status["state"] != "succeeded":
            if status["state"] in {"queued", "running"}:
                raise LocalEvidenceUnavailableError("purge job is retryable")
            if status["state"] == "failed" and status["result_code"] == "retry_exhausted":
                raise LocalEvidenceUnavailableError("purge job exhausted retryable attempts")
            raise LocalEvidenceInvalidArgumentError("purge job did not complete")
        _finalize_workspace_purge(target, job_id=admission["job_id"], revalidate=revalidate_target)
        completed = True
        return WorktreePurgeResponse(
            workspace_id=target["workspace_id"], job_id=admission["job_id"]
        )
    finally:
        if not completed:
            worker_fence.discard()
        worker_fence.release()


def worktree(
    action: Annotated[
        Literal["list", "init", "purge", "diff"],
        Field(description="Closed worktree action: list, init, purge, or diff."),
    ],
    path: Annotated[
        str | None,
        Field(description="Canonical existing sibling worktree path; valid only for init."),
    ] = None,
    workspace_id: Annotated[
        str | None,
        Field(description="Exact initialized workspace identity; valid for purge or diff."),
    ] = None,
    other_workspace_id: Annotated[
        str | None,
        Field(description="Distinct initialized workspace identity; valid only for diff."),
    ] = None,
    limit: Annotated[
        int | None,
        Field(description="Maximum identities per diff change group; valid only for diff."),
    ] = None,
) -> WorktreeResponse:
    """List/init/diff sibling cached worktrees or synchronously purge one orphan cache."""
    try:
        request = WorktreeRequest.model_validate(
            {
                "action": action,
                "path": path,
                "workspace_id": workspace_id,
                "other_workspace_id": other_workspace_id,
                "limit": limit,
            }
        )
    except ValidationError as error:
        raise LocalEvidenceInvalidArgumentError("Invalid worktree action request") from error
    if request.action in {"init", "purge"}:
        require_local_mcp_write_contract()
    if request.action == "purge":
        assert request.workspace_id is not None
        return _purge_workspace(request.workspace_id)
    records = _discovered_worktrees()
    if request.action == "list":
        entries = [_worktree_entry(record) for record in records]
        confirmed = [_worktree_entry(record) for record in records]
        if entries != confirmed:
            raise LocalEvidenceUnavailableError(
                "worktree list generation changed during projection"
            )
        return WorktreeListResponse(worktrees=confirmed)
    if request.action == "init":
        current = _workspace()
        if request.path is None:
            target = current.root
        else:
            raw = Path(request.path)
            if not raw.is_absolute():
                raise LocalEvidenceInvalidArgumentError("init path must be canonical and absolute")
            try:
                target = raw.resolve(strict=True)
            except OSError as error:
                raise LocalEvidenceInvalidArgumentError("init path is unavailable") from error
            if str(target) != request.path:
                raise LocalEvidenceInvalidArgumentError("init path must be canonical")
        if target not in {record.root for record in records if record.state != "orphaned"}:
            raise LocalEvidenceInvalidArgumentError("init path is not a same-common-dir worktree")
        if current.common_dir_identity is None:
            raise LocalEvidenceInvalidArgumentError("init repository generation is unavailable")
        initialized = resolve_workspace_root(
            target,
            cache_root=_cache_root(),
            expected_common_dir_identity=current.common_dir_identity,
        )
        refreshed = _discovered_worktrees()
        record = next(
            (item for item in refreshed if item.workspace_id == initialized.workspace_id),
            None,
        )
        if record is None:
            raise LocalEvidenceInvalidArgumentError("initialized worktree is not discoverable")
        return WorktreeInitResponse(worktree=_worktree_entry(record))
    assert request.workspace_id is not None and request.other_workspace_id is not None
    known_records = {
        record.workspace_id: record for record in records if record.state != "uninitialized"
    }
    known_ids = set(known_records)
    if request.workspace_id not in known_ids or request.other_workspace_id not in known_ids:
        raise LocalEvidenceInvalidArgumentError("diff requires initialized workspace identities")
    response: WorktreeDiffResponse = _snapshot_diff.compare_snapshots(
        workspace_from_manifest(_cache_root(), request.workspace_id),
        workspace_from_manifest(_cache_root(), request.other_workspace_id),
        limit=request.limit or 20,
        base_require_current=known_records[request.workspace_id].state == "active",
        other_require_current=known_records[request.other_workspace_id].state == "active",
        check=_code_map_query.require_workspace_request_remaining,
    )
    return response

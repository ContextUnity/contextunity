from __future__ import annotations

import fcntl
import os
import time
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path

from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.workspace.identity import (
    CommonDirectoryIdentity,
    LocalWorkspace,
    read_workspace_manifest_path,
    workspace_lock,
)

from .contracts import WorkspacePurgeFinalization
from .errors import ForgeJobHandlerError, ForgeJobStorageError
from .repository import ForgeJobRepository
from .repository_purge_inventory import (
    workspace_purge_tombstone_name,
    workspace_purge_tombstone_name_matches_workspace,
)
from .store_lock import SIDECAR_LOCK_NAME, STORE_LOCK_NAME, JobStoreLease, job_store_lock
from .workspace_purge_execution import (
    AdmittedOrphanWorkspace,
    WriteGuard,
    validate_admitted_orphan,
)
from .workspace_purge_files import (
    CACHE_LOCK_FILES,
    CODE_MAP_FILES,
    EMPTY_CACHE_DIRECTORIES,
    JOB_FILES,
    MANIFEST,
    MARKER,
    assert_expected_entries,
    assert_terminal_authority,
    check_effect,
    entries,
    exclusive_directory,
    open_directory,
    remove_empty_private_directory,
    rename_cache_to_tombstone,
    unlink_regular,
)

_RECOVERY_CONFLICT = "workspace_purge_recovery_conflict"


def _tombstone_candidates(cache_parent: Path, workspace_id: str) -> list[Path]:
    prefix = f".{workspace_id}."
    candidates = sorted(
        path
        for path in cache_parent.iterdir()
        if path.name.startswith(prefix) and path.name.endswith(".purging")
    )
    if len(candidates) > 1:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    return candidates


def _workspace(target: AdmittedOrphanWorkspace) -> LocalWorkspace:
    return LocalWorkspace(
        root=Path(target["root"]),
        workspace_root=Path(target["root"]).parent,
        cache_dir=Path(target.get("fenced_cache_dir", target["cache_dir"])),
        workspace_id=target["workspace_id"],
        common_dir=Path(target["common_dir"]),
        common_dir_identity=CommonDirectoryIdentity(
            path=Path(target["common_dir"]),
            device=target["common_dir_device"],
            inode=target["common_dir_inode"],
        ),
        instance_token=target["instance_token"],
    )


def _cleanup_tombstone(
    tombstone: Path,
    *,
    workspace_id: str,
    job_id: str | None,
    instance_token: str | None,
    cache_parent: Path,
    deadline: float | None,
    cancelled: Callable[[], bool] | None,
    guard: WriteGuard | None,
    store_lease: JobStoreLease | None = None,
    directory_fd: int | None = None,
    directory_fenced: bool = False,
) -> WorkspacePurgeFinalization:
    parent, directory = open_directory(cache_parent), -1
    locked = directory_fenced
    acquired_directory_lock = False
    try:
        directory = os.dup(directory_fd) if directory_fd is not None else open_directory(tombstone)
        while not locked:
            check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                time.sleep(0.05)
            else:
                locked = True
                acquired_directory_lock = True

        def check_store_wait() -> None:
            check_effect(deadline=deadline, cancelled=cancelled, guard=guard)

        store_fence = (
            nullcontext(store_lease)
            if store_lease is not None
            else job_store_lock(
                tombstone, exclusive=True, directory_fd=directory, check=check_store_wait
            )
        )
        with store_fence as active_lease:
            assert active_lease is not None
            values = entries(directory, deadline=deadline, cancelled=cancelled)
            assert_expected_entries(values)
            payload_values = values - {STORE_LOCK_NAME, SIDECAR_LOCK_NAME}
            if "forge-jobs.sqlite3" in payload_values:
                repository = ForgeJobRepository(
                    tombstone / "forge-jobs.sqlite3",
                    create=False,
                    workspace_id=workspace_id,
                    bound_directory_fd=directory,
                    store_lease=active_lease,
                )
                resolved_job_id = job_id or repository.latest_succeeded_workspace_purge_job(
                    workspace_id=workspace_id
                )
                if resolved_job_id is None:
                    raise ForgeJobHandlerError("workspace_purge_not_terminal", retryable=False)
                assert_terminal_authority(
                    tombstone,
                    workspace_id=workspace_id,
                    job_id=resolved_job_id,
                    tombstone=tombstone.name,
                    directory_fd=directory,
                    store_lease=active_lease,
                )
                job_id = resolved_job_id
            elif MANIFEST not in payload_values and not (
                not payload_values
                and workspace_purge_tombstone_name_matches_workspace(
                    tombstone=tombstone.name,
                    workspace_id=workspace_id,
                    instance_token=instance_token,
                )
            ):
                raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
            if payload_values:
                for name in (*CODE_MAP_FILES, *CACHE_LOCK_FILES[:-2], MARKER):
                    check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                    unlink_regular(directory, name)
                    check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                unlink_regular(directory, MANIFEST)
                check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                for name in JOB_FILES[:-1]:
                    check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                    unlink_regular(directory, name)
                    check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
                unlink_regular(directory, JOB_FILES[-1])
            for name in EMPTY_CACHE_DIRECTORIES:
                remove_empty_private_directory(directory, name)
        unlink_regular(directory, STORE_LOCK_NAME)
        unlink_regular(directory, SIDECAR_LOCK_NAME)
        if entries(directory, deadline=None, cancelled=None):
            raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True)
        os.fsync(directory)
        os.rmdir(tombstone.name, dir_fd=parent)
        os.fsync(parent)
        return {"workspace_id": workspace_id, "tombstone": tombstone.name, "job_id": job_id}
    except (OSError, ForgeJobStorageError, ConfigurationError) as error:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True) from error
    finally:
        if acquired_directory_lock and directory >= 0:
            fcntl.flock(directory, fcntl.LOCK_UN)
        if directory >= 0:
            os.close(directory)
        os.close(parent)


def _validate_existing_tombstone(
    tombstone: Path, *, target: AdmittedOrphanWorkspace, job_id: str
) -> None:
    database_present = (tombstone / "forge-jobs.sqlite3").exists()
    if database_present and not (tombstone / MANIFEST).exists():
        assert_terminal_authority(
            tombstone,
            workspace_id=target["workspace_id"],
            job_id=job_id,
            tombstone=tombstone.name,
        )
        return
    directory = open_directory(tombstone)
    try:
        values = entries(directory, deadline=None, cancelled=None)
    finally:
        os.close(directory)
    if not values and workspace_purge_tombstone_name_matches_workspace(
        tombstone=tombstone.name,
        workspace_id=target["workspace_id"],
        instance_token=target["instance_token"],
    ):
        return
    try:
        manifest = read_workspace_manifest_path(tombstone, target["workspace_id"])
    except Exception as error:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False) from error
    if (
        manifest.root != Path(target["root"])
        or manifest.common_dir != Path(target["common_dir"])
        or manifest.common_dir_identity.device != target["common_dir_device"]
        or manifest.common_dir_identity.inode != target["common_dir_inode"]
        or manifest.instance_token != target["instance_token"]
    ):
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    if database_present:
        assert_terminal_authority(
            tombstone,
            workspace_id=target["workspace_id"],
            job_id=job_id,
            tombstone=tombstone.name,
        )


def finalize_workspace_purge(
    target: AdmittedOrphanWorkspace,
    *,
    cache_parent: Path,
    job_id: str,
    cleanup_guard: WriteGuard | None = None,
    revalidate: Callable[[], None] | None = None,
    deadline: float | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> WorkspacePurgeFinalization:
    target = validate_admitted_orphan(target, require_cache=False)
    parent = cache_parent.resolve(strict=True)
    if Path(target["cache_dir"]).parent != parent:
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    tombstone = parent / workspace_purge_tombstone_name(
        workspace_id=target["workspace_id"], instance_token=target["instance_token"]
    )
    candidates = _tombstone_candidates(parent, target["workspace_id"])
    if candidates and candidates[0] != tombstone:
        raise ForgeJobHandlerError("workspace_purge_recovery_conflict", retryable=False)
    if tombstone.exists() or tombstone.is_symlink():
        _validate_existing_tombstone(tombstone, target=target, job_id=job_id)
        return _cleanup_tombstone(
            tombstone,
            workspace_id=target["workspace_id"],
            job_id=job_id,
            instance_token=target["instance_token"],
            cache_parent=parent,
            deadline=deadline,
            cancelled=cancelled,
            guard=cleanup_guard,
        )
    target = validate_admitted_orphan(target)
    if revalidate is not None:
        revalidate()
    check_effect(deadline=deadline, cancelled=cancelled, guard=cleanup_guard)
    try:
        fenced_cache = Path(target.get("fenced_cache_dir", target["cache_dir"]))
        with workspace_lock(_workspace(target), directory_fd=target.get("fenced_cache_fd")):
            with exclusive_directory(
                fenced_cache,
                directory_fd=target.get("fenced_cache_fd"),
                deadline=deadline,
                cancelled=cancelled,
                guard=cleanup_guard,
            ) as store_directory:

                def check_store_wait() -> None:
                    check_effect(deadline=deadline, cancelled=cancelled, guard=cleanup_guard)

                with job_store_lock(
                    fenced_cache,
                    exclusive=True,
                    directory_fd=store_directory,
                    check=check_store_wait,
                ) as store_lease:
                    assert_terminal_authority(
                        fenced_cache,
                        workspace_id=target["workspace_id"],
                        job_id=job_id,
                        tombstone=tombstone.name,
                        directory_fd=store_directory,
                        store_lease=store_lease,
                    )
                    if revalidate is not None:
                        revalidate()
                    check_effect(deadline=deadline, cancelled=cancelled, guard=cleanup_guard)
                    rename_cache_to_tombstone(parent, target, tombstone)
                    return _cleanup_tombstone(
                        tombstone,
                        workspace_id=target["workspace_id"],
                        job_id=job_id,
                        instance_token=target["instance_token"],
                        cache_parent=parent,
                        deadline=deadline,
                        cancelled=cancelled,
                        guard=cleanup_guard,
                        store_lease=store_lease,
                        directory_fd=store_directory,
                        directory_fenced=True,
                    )
    except (OSError, ForgeJobStorageError, ConfigurationError) as error:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True) from error
    raise AssertionError("workspace purge finalization did not return")


def discover_workspace_purge_finalization(
    cache_parent: Path, workspace_id: str
) -> WorkspacePurgeFinalization | None:
    parent = cache_parent.resolve(strict=True)
    candidates = _tombstone_candidates(parent, workspace_id)
    if not candidates:
        return None
    tombstone = candidates[0]
    directory = open_directory(tombstone)
    try:
        values = entries(directory, deadline=None, cancelled=None)
    finally:
        os.close(directory)
    assert_expected_entries(values)
    if not values:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    if MANIFEST in values:
        try:
            manifest = read_workspace_manifest_path(tombstone, workspace_id)
        except Exception as error:
            raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False) from error
        if tombstone.name != workspace_purge_tombstone_name(
            workspace_id=workspace_id, instance_token=manifest.instance_token
        ):
            raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    elif "forge-jobs.sqlite3" not in values:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    if "forge-jobs.sqlite3" in values:
        job_id = ForgeJobRepository(
            tombstone / "forge-jobs.sqlite3", create=False, workspace_id=workspace_id
        ).latest_succeeded_workspace_purge_job(workspace_id=workspace_id)
        if job_id is None:
            raise ForgeJobHandlerError("workspace_purge_not_terminal", retryable=False)
        assert_terminal_authority(
            tombstone,
            workspace_id=workspace_id,
            job_id=job_id,
            tombstone=tombstone.name,
        )
        return {"workspace_id": workspace_id, "tombstone": tombstone.name, "job_id": job_id}
    return {"workspace_id": workspace_id, "tombstone": tombstone.name, "job_id": None}


def resume_workspace_purge_finalization(
    finalization: WorkspacePurgeFinalization,
    *,
    cache_parent: Path,
    cleanup_guard: WriteGuard | None = None,
    deadline: float | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> WorkspacePurgeFinalization:
    if finalization["job_id"] is None:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    return _cleanup_tombstone(
        cache_parent / finalization["tombstone"],
        workspace_id=finalization["workspace_id"],
        job_id=finalization["job_id"],
        instance_token=None,
        cache_parent=cache_parent,
        deadline=deadline,
        cancelled=cancelled,
        guard=cleanup_guard,
    )


__all__ = [
    "WorkspacePurgeFinalization",
    "discover_workspace_purge_finalization",
    "finalize_workspace_purge",
    "resume_workspace_purge_finalization",
]

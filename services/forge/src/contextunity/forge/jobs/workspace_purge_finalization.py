from __future__ import annotations

import fcntl
import os
import stat
import time
from collections.abc import Callable
from pathlib import Path

from contextunity.forge.workspace.identity import (
    CommonDirectoryIdentity,
    LocalWorkspace,
    read_workspace_manifest_path,
    workspace_lock,
)

from .contracts import WorkspacePurgeFinalization
from .errors import ForgeJobHandlerError
from .repository import ForgeJobRepository
from .repository_purge_inventory import (
    workspace_purge_tombstone_name,
    workspace_purge_tombstone_name_matches_workspace,
)
from .workspace_purge_execution import AdmittedOrphanWorkspace, WriteGuard, validate_admitted_orphan

_CODE_MAP_FILES = (
    "code-map.sqlite",
    "code-map.sqlite-journal",
    "code-map.sqlite-shm",
    "code-map.sqlite-wal",
)
_JOB_FILES = (
    "forge-jobs.sqlite3-wal",
    "forge-jobs.sqlite3-shm",
    "forge-jobs.sqlite3-journal",
    "forge-jobs.sqlite3",
)
_CACHE_LOCK_FILES = ("forge-jobs-worker.lock", "workspace-cache.lock")
_MANIFEST = "workspace-manifest.json"
_MARKER = ".workspace-instance"
_MAX_ENTRIES = 16
_RECOVERY_CONFLICT = "workspace_purge_recovery_conflict"


def _check(
    *, deadline: float | None, cancelled: Callable[[], bool] | None, guard: WriteGuard | None
) -> None:
    if (deadline is not None and time.monotonic() >= deadline) or (
        cancelled is not None and cancelled()
    ):
        raise ForgeJobHandlerError("workspace_purge_request_interrupted", retryable=True)
    if guard is not None:
        guard()


def _open_directory(path: Path) -> int:
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
    except OSError as error:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True) from error
    metadata = os.fstat(descriptor)
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid():
        os.close(descriptor)
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    return descriptor


def _entries(
    directory: int, *, deadline: float | None, cancelled: Callable[[], bool] | None
) -> set[str]:
    values: set[str] = set()
    with os.scandir(f"/proc/self/fd/{directory}") as iterator:
        for entry in iterator:
            _check(deadline=deadline, cancelled=cancelled, guard=None)
            values.add(entry.name)
            if len(values) > _MAX_ENTRIES:
                raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True)
    return values


def _unlink_regular(directory: int, name: str) -> None:
    try:
        metadata = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid():
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    os.unlink(name, dir_fd=directory)


def _assert_expected_entries(entries: set[str]) -> None:
    if entries - {*_CODE_MAP_FILES, *_JOB_FILES, *_CACHE_LOCK_FILES, _MANIFEST, _MARKER}:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True)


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


def _assert_terminal(
    database_directory: Path,
    *,
    workspace_id: str,
    job_id: str,
    tombstone: str,
    directory_fd: int | None = None,
) -> None:
    repository = ForgeJobRepository(
        database_directory / "forge-jobs.sqlite3",
        create=False,
        workspace_id=workspace_id,
        bound_directory_fd=directory_fd,
    )
    authority = repository.workspace_purge_authority(workspace_id=workspace_id, job_id=job_id)
    if authority is None or authority["tombstone"] != tombstone:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)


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
) -> WorkspacePurgeFinalization:
    parent, directory, locked = _open_directory(cache_parent), -1, False
    try:
        directory = _open_directory(tombstone)
        entries = _entries(directory, deadline=deadline, cancelled=cancelled)
        _assert_expected_entries(entries)
        if "forge-jobs.sqlite3" in entries:
            resolved_job_id = job_id or ForgeJobRepository(
                tombstone / "forge-jobs.sqlite3", create=False, workspace_id=workspace_id
            ).latest_succeeded_workspace_purge_job(workspace_id=workspace_id)
            if resolved_job_id is None:
                raise ForgeJobHandlerError("workspace_purge_not_terminal", retryable=False)
            _assert_terminal(
                tombstone,
                workspace_id=workspace_id,
                job_id=resolved_job_id,
                tombstone=tombstone.name,
            )
            job_id = resolved_job_id
        elif _MANIFEST not in entries and not (
            not entries
            and workspace_purge_tombstone_name_matches_workspace(
                tombstone=tombstone.name,
                workspace_id=workspace_id,
                instance_token=instance_token,
            )
        ):
            raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
        while not locked:
            _check(deadline=deadline, cancelled=cancelled, guard=guard)
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                time.sleep(0.05)
            else:
                locked = True
        if entries:
            for name in (*_CODE_MAP_FILES, *_CACHE_LOCK_FILES, _MARKER):
                _check(deadline=deadline, cancelled=cancelled, guard=guard)
                _unlink_regular(directory, name)
                _check(deadline=deadline, cancelled=cancelled, guard=guard)
            _check(deadline=deadline, cancelled=cancelled, guard=guard)
            _unlink_regular(directory, _MANIFEST)
            _check(deadline=deadline, cancelled=cancelled, guard=guard)
            for name in _JOB_FILES[:-1]:
                _check(deadline=deadline, cancelled=cancelled, guard=guard)
                _unlink_regular(directory, name)
                _check(deadline=deadline, cancelled=cancelled, guard=guard)
            _check(deadline=deadline, cancelled=cancelled, guard=guard)
            _unlink_regular(directory, _JOB_FILES[-1])
        if _entries(directory, deadline=None, cancelled=None):
            raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True)
        os.fsync(directory)
        os.rmdir(tombstone.name, dir_fd=parent)
        os.fsync(parent)
        return {"workspace_id": workspace_id, "tombstone": tombstone.name, "job_id": job_id}
    except OSError as error:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True) from error
    finally:
        if locked and directory >= 0:
            fcntl.flock(directory, fcntl.LOCK_UN)
        if directory >= 0:
            os.close(directory)
        os.close(parent)


def _validate_existing_tombstone(
    tombstone: Path, *, target: AdmittedOrphanWorkspace, job_id: str
) -> None:
    database_present = (tombstone / "forge-jobs.sqlite3").exists()
    if database_present and not (tombstone / _MANIFEST).exists():
        _assert_terminal(
            tombstone,
            workspace_id=target["workspace_id"],
            job_id=job_id,
            tombstone=tombstone.name,
        )
        return
    directory = _open_directory(tombstone)
    try:
        entries = _entries(directory, deadline=None, cancelled=None)
    finally:
        os.close(directory)
    if not entries and workspace_purge_tombstone_name_matches_workspace(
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
        _assert_terminal(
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
    _check(deadline=deadline, cancelled=cancelled, guard=cleanup_guard)
    _assert_terminal(
        Path(target.get("fenced_cache_dir", target["cache_dir"])),
        workspace_id=target["workspace_id"],
        job_id=job_id,
        tombstone=tombstone.name,
        directory_fd=target.get("fenced_cache_fd"),
    )
    try:
        with workspace_lock(
            _workspace(target), directory_fd=target.get("fenced_cache_fd")
        ):
            if revalidate is not None:
                revalidate()
            _check(deadline=deadline, cancelled=cancelled, guard=cleanup_guard)
            parent_descriptor = _open_directory(parent)
            try:
                source = os.stat(
                    target["workspace_id"], dir_fd=parent_descriptor, follow_symlinks=False
                )
                if (source.st_dev, source.st_ino) != (
                    target.get("cache_dir_device"),
                    target.get("cache_dir_inode"),
                ):
                    raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
                os.rename(
                    target["workspace_id"],
                    tombstone.name,
                    src_dir_fd=parent_descriptor,
                    dst_dir_fd=parent_descriptor,
                )
                moved = os.stat(tombstone.name, dir_fd=parent_descriptor, follow_symlinks=False)
                if (moved.st_dev, moved.st_ino) != (
                    target.get("cache_dir_device"),
                    target.get("cache_dir_inode"),
                ):
                    os.rename(
                        tombstone.name,
                        target["workspace_id"],
                        src_dir_fd=parent_descriptor,
                        dst_dir_fd=parent_descriptor,
                    )
                    raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
            finally:
                os.close(parent_descriptor)
        parent_descriptor = _open_directory(parent)
        try:
            os.fsync(parent_descriptor)
        finally:
            os.close(parent_descriptor)
    except OSError as error:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True) from error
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


def discover_workspace_purge_finalization(
    cache_parent: Path, workspace_id: str
) -> WorkspacePurgeFinalization | None:
    parent = cache_parent.resolve(strict=True)
    candidates = _tombstone_candidates(parent, workspace_id)
    if not candidates:
        return None
    tombstone = candidates[0]
    directory = _open_directory(tombstone)
    try:
        entries = _entries(directory, deadline=None, cancelled=None)
    finally:
        os.close(directory)
    _assert_expected_entries(entries)
    if not entries:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    if _MANIFEST in entries:
        try:
            manifest = read_workspace_manifest_path(tombstone, workspace_id)
        except Exception as error:
            raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False) from error
        if tombstone.name != workspace_purge_tombstone_name(
            workspace_id=workspace_id, instance_token=manifest.instance_token
        ):
            raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    elif "forge-jobs.sqlite3" not in entries:
        raise ForgeJobHandlerError(_RECOVERY_CONFLICT, retryable=False)
    if "forge-jobs.sqlite3" in entries:
        job_id = ForgeJobRepository(
            tombstone / "forge-jobs.sqlite3", create=False, workspace_id=workspace_id
        ).latest_succeeded_workspace_purge_job(workspace_id=workspace_id)
        if job_id is None:
            raise ForgeJobHandlerError("workspace_purge_not_terminal", retryable=False)
        _assert_terminal(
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

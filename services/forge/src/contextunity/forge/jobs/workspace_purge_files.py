"""Bounded filesystem primitives for workspace-purge finalization."""

from __future__ import annotations

import fcntl
import os
import stat
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from .errors import ForgeJobHandlerError
from .repository import ForgeJobRepository
from .store_lock import SIDECAR_LOCK_NAME, STORE_LOCK_NAME, JobStoreLease
from .workspace_purge_execution import AdmittedOrphanWorkspace, WriteGuard

CODE_MAP_FILES = (
    "code-map.sqlite",
    "code-map.sqlite-journal",
    "code-map.sqlite-shm",
    "code-map.sqlite-wal",
)
JOB_FILES = (
    "forge-jobs.sqlite3-wal",
    "forge-jobs.sqlite3-shm",
    "forge-jobs.sqlite3-journal",
    "forge-jobs.sqlite3",
)
CACHE_LOCK_FILES = (
    "forge-jobs-worker.lock",
    "workspace-cache.lock",
    STORE_LOCK_NAME,
    SIDECAR_LOCK_NAME,
)
MANIFEST = "workspace-manifest.json"
MARKER = ".workspace-instance"
EMPTY_CACHE_DIRECTORIES = (".code-map-snapshots",)
_MAX_ENTRIES = 16


def check_effect(
    *, deadline: float | None, cancelled: Callable[[], bool] | None, guard: WriteGuard | None
) -> None:
    if (deadline is not None and time.monotonic() >= deadline) or (
        cancelled is not None and cancelled()
    ):
        raise ForgeJobHandlerError("workspace_purge_request_interrupted", retryable=True)
    if guard is not None:
        guard()


def open_directory(path: Path) -> int:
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


@contextmanager
def exclusive_directory(
    path: Path,
    *,
    directory_fd: int | None,
    deadline: float | None,
    cancelled: Callable[[], bool] | None,
    guard: WriteGuard | None,
) -> Generator[int]:
    directory = os.dup(directory_fd) if directory_fd is not None else open_directory(path)
    locked = False
    try:
        while not locked:
            check_effect(deadline=deadline, cancelled=cancelled, guard=guard)
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                time.sleep(0.05)
            else:
                locked = True
        yield directory
    finally:
        if locked:
            fcntl.flock(directory, fcntl.LOCK_UN)
        os.close(directory)


def entries(
    directory: int, *, deadline: float | None, cancelled: Callable[[], bool] | None
) -> set[str]:
    values: set[str] = set()
    with os.scandir(f"/proc/self/fd/{directory}") as iterator:
        for entry in iterator:
            check_effect(deadline=deadline, cancelled=cancelled, guard=None)
            values.add(entry.name)
            if len(values) > _MAX_ENTRIES:
                raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True)
    return values


def unlink_regular(directory: int, name: str) -> None:
    try:
        metadata = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid():
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    os.unlink(name, dir_fd=directory)


def remove_empty_private_directory(directory: int, name: str) -> None:
    """Remove one owned, empty cache directory without admitting arbitrary contents."""
    try:
        metadata = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) & 0o077
    ):
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    try:
        os.rmdir(name, dir_fd=directory)
    except OSError as error:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True) from error


def assert_expected_entries(values: set[str]) -> None:
    if values - {
        *CODE_MAP_FILES,
        *JOB_FILES,
        *CACHE_LOCK_FILES,
        *EMPTY_CACHE_DIRECTORIES,
        MANIFEST,
        MARKER,
    }:
        raise ForgeJobHandlerError("workspace_store_cleanup_failed", retryable=True)


def rename_cache_to_tombstone(
    parent: Path, target: AdmittedOrphanWorkspace, tombstone: Path
) -> None:
    parent_descriptor = open_directory(parent)
    try:
        source = os.stat(target["workspace_id"], dir_fd=parent_descriptor, follow_symlinks=False)
        expected = target.get("cache_dir_device"), target.get("cache_dir_inode")
        if (source.st_dev, source.st_ino) != expected:
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
        os.rename(
            target["workspace_id"],
            tombstone.name,
            src_dir_fd=parent_descriptor,
            dst_dir_fd=parent_descriptor,
        )
        moved = os.stat(tombstone.name, dir_fd=parent_descriptor, follow_symlinks=False)
        if (moved.st_dev, moved.st_ino) != expected:
            os.rename(
                tombstone.name,
                target["workspace_id"],
                src_dir_fd=parent_descriptor,
                dst_dir_fd=parent_descriptor,
            )
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    finally:
        os.close(parent_descriptor)
    parent_descriptor = open_directory(parent)
    try:
        os.fsync(parent_descriptor)
    finally:
        os.close(parent_descriptor)


def assert_terminal_authority(
    database_directory: Path,
    *,
    workspace_id: str,
    job_id: str,
    tombstone: str,
    directory_fd: int | None = None,
    store_lease: JobStoreLease | None = None,
) -> None:
    repository = ForgeJobRepository(
        database_directory / "forge-jobs.sqlite3",
        create=False,
        workspace_id=workspace_id,
        bound_directory_fd=directory_fd,
        store_lease=store_lease,
    )
    authority = repository.workspace_purge_authority(workspace_id=workspace_id, job_id=job_id)
    if authority is None or authority["tombstone"] != tombstone:
        raise ForgeJobHandlerError("workspace_purge_recovery_conflict", retryable=False)


__all__ = [
    "CACHE_LOCK_FILES",
    "CODE_MAP_FILES",
    "EMPTY_CACHE_DIRECTORIES",
    "JOB_FILES",
    "MANIFEST",
    "MARKER",
    "assert_expected_entries",
    "assert_terminal_authority",
    "check_effect",
    "entries",
    "exclusive_directory",
    "open_directory",
    "rename_cache_to_tombstone",
    "remove_empty_private_directory",
    "unlink_regular",
]

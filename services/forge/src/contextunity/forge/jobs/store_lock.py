"""Cross-process lifetime fence for the Forge jobs SQLite store."""

from __future__ import annotations

import fcntl
import os
import stat
import sys
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from .errors import ForgeJobStorageError

STORE_LOCK_NAME = "forge-jobs-store.lock"
SIDECAR_LOCK_NAME = "forge-jobs-sidecar.lock"
_LOCK_NAMES = frozenset({STORE_LOCK_NAME, SIDECAR_LOCK_NAME})
_LEASE_TOKEN = object()


class JobStoreLease:
    """Unforgeable process-local capability tied to one live lock descriptor."""

    __slots__ = (
        "_active",
        "_descriptor",
        "_directory_identity",
        "_exclusive",
        "_lock_identity",
        "_lock_name",
    )

    def __init__(
        self,
        *,
        descriptor: int,
        directory_identity: tuple[int, int],
        lock_identity: tuple[int, int],
        lock_name: str = STORE_LOCK_NAME,
        exclusive: bool,
        token: object,
    ) -> None:
        if token is not _LEASE_TOKEN:
            raise TypeError("JobStoreLease is owned by job_store_lock")
        self._descriptor = descriptor
        self._directory_identity = directory_identity
        self._lock_identity = lock_identity
        self._lock_name = lock_name
        self._exclusive = exclusive
        self._active = True

    def deactivate(self) -> None:
        self._active = False

    def __copy__(self) -> JobStoreLease:
        raise TypeError("JobStoreLease cannot be copied")

    def __deepcopy__(self, memo: dict[int, object]) -> JobStoreLease:
        del memo
        raise TypeError("JobStoreLease cannot be copied")

    def __reduce__(self) -> str | tuple[object, ...]:
        raise TypeError("JobStoreLease cannot be serialized")

    def validate(self, directory: int, *, require_exclusive: bool) -> None:
        if not self._active:
            raise ForgeJobStorageError("Forge job store lease is inactive")
        directory_metadata = os.fstat(directory)
        lock_metadata = os.fstat(self._descriptor)
        if (lock_metadata.st_dev, lock_metadata.st_ino) != self._lock_identity:
            raise ForgeJobStorageError("Forge job store lease descriptor changed")
        if (directory_metadata.st_dev, directory_metadata.st_ino) != self._directory_identity:
            raise ForgeJobStorageError("Forge job store lease directory changed")
        current = os.stat(self._lock_name, dir_fd=directory, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != self._lock_identity:
            raise ForgeJobStorageError("Forge job store lease lock changed")
        if require_exclusive and not self._exclusive:
            raise ForgeJobStorageError("Forge job store lease is not exclusive")


def validate_job_store_lease(
    directory: int, lease: JobStoreLease, *, require_exclusive: bool
) -> None:
    lease.validate(directory, require_exclusive=require_exclusive)


@contextmanager
def job_store_lock(
    directory: Path,
    *,
    exclusive: bool,
    directory_fd: int | None = None,
    check: Callable[[], None] | None = None,
    lock_name: str = STORE_LOCK_NAME,
) -> Generator[JobStoreLease]:
    """Fence SQLite access and destructive cleanup on one canonical inode."""
    if lock_name not in _LOCK_NAMES:
        raise ValueError("Forge job store lock name is invalid")
    try:
        parent = (
            os.open(f"/proc/self/fd/{directory_fd}/.", os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY)
            if directory_fd is not None
            else os.open(directory, os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
        )
    except OSError as error:
        raise ForgeJobStorageError("Forge job store lock is unavailable") from error
    descriptor = -1
    locked = False
    lease: JobStoreLease | None = None
    try:
        try:
            descriptor = os.open(
                lock_name,
                os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
                dir_fd=parent,
            )
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or metadata.st_nlink != 1
                or stat.S_IMODE(metadata.st_mode) != 0o600
            ):
                raise ForgeJobStorageError("Forge job store lock is unsafe")
            operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            if check is None:
                fcntl.flock(descriptor, operation)
            else:
                while True:
                    check()
                    try:
                        fcntl.flock(descriptor, operation | fcntl.LOCK_NB)
                    except BlockingIOError:
                        time.sleep(0.05)
                    else:
                        break
            locked = True
            current = os.stat(lock_name, dir_fd=parent, follow_symlinks=False)
            if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
                raise ForgeJobStorageError("Forge job store lock changed during acquisition")
        except OSError as error:
            raise ForgeJobStorageError("Forge job store lock is unavailable") from error
        directory_metadata = os.fstat(parent)
        lease = JobStoreLease(
            descriptor=descriptor,
            directory_identity=(directory_metadata.st_dev, directory_metadata.st_ino),
            lock_identity=(metadata.st_dev, metadata.st_ino),
            lock_name=lock_name,
            exclusive=exclusive,
            token=_LEASE_TOKEN,
        )
        yield lease
    finally:
        active_error = sys.exception() is not None
        cleanup_error: OSError | None = None
        if lease is not None:
            lease.deactivate()
        try:
            if locked:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        except OSError as error:
            cleanup_error = error
        try:
            if descriptor >= 0:
                os.close(descriptor)
        except OSError as error:
            cleanup_error = cleanup_error or error
        try:
            os.close(parent)
        except OSError as error:
            cleanup_error = cleanup_error or error
        if cleanup_error is not None and not active_error:
            raise ForgeJobStorageError("Forge job store lock cleanup failed") from cleanup_error


__all__ = ["JobStoreLease", "STORE_LOCK_NAME", "job_store_lock", "validate_job_store_lease"]

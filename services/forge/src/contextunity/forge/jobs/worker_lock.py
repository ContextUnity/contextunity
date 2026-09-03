"""Canonical workspace-scoped operating-system lock for Forge maintenance workers."""

from __future__ import annotations

import fcntl
import json
import math
import os
import stat
import time
from pathlib import Path
from types import TracebackType


class ForgeWorkerLock:
    """Wait for and hold one advisory process lock for a complete worker lifetime."""

    def __init__(
        self,
        path: Path,
        *,
        timeout_seconds: float | None = None,
        owner_contract: str | None = None,
        preserve_provenance: bool = False,
    ) -> None:
        if timeout_seconds is not None and (
            not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 300
        ):
            raise ValueError("timeout_seconds must be between 0 and 300")
        if owner_contract is not None and (
            len(owner_contract) > 80 or not owner_contract.isprintable()
        ):
            raise ValueError("owner_contract must be a printable value up to 80 characters")
        self._path = path
        self._timeout_seconds = timeout_seconds
        self._owner_contract = owner_contract or "standalone"
        self._preserve_provenance = preserve_provenance
        self._fd: int | None = None
        self._parent_fd: int | None = None
        self._created = False
        self._discard_created = False

    def _open(self) -> int:
        if not self._preserve_provenance:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        parent_fd = os.open(
            self._path.parent,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
        fd: int | None = None
        try:
            try:
                fd = os.open(
                    self._path.name,
                    os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=parent_fd,
                )
            except FileExistsError:
                fd = os.open(
                    self._path.name,
                    os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW,
                    dir_fd=parent_fd,
                )
            else:
                self._created = True
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid():
                raise OSError(f"Forge worker lock is not a regular file: {self._path}")
            if self._preserve_provenance:
                if metadata.st_mode & 0o777 != 0o600:
                    raise OSError(f"Forge worker lock has an unsafe mode: {self._path}")
            else:
                os.fchmod(fd, 0o600)
        except BaseException:
            try:
                if fd is not None:
                    os.close(fd)
            finally:
                os.close(parent_fd)
            raise
        self._parent_fd = parent_fd
        return fd

    def try_acquire(self) -> bool:
        """Attempt one non-blocking acquisition without retaining a failed descriptor."""
        if self._fd is not None:
            return True
        fd = self._open()
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._release_failed_acquisition(fd)
            return False
        except OSError:
            self._release_failed_acquisition(fd)
            raise
        assert self._parent_fd is not None
        try:
            current = os.stat(self._path.name, dir_fd=self._parent_fd, follow_symlinks=False)
            metadata = os.fstat(fd)
            if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
                raise OSError(f"Forge worker lock changed during acquisition: {self._path}")
            if not self._preserve_provenance:
                self._record_owner(fd)
        except BaseException:
            self._release_failed_acquisition(fd)
            raise
        self._fd = fd
        return True

    def _release_failed_acquisition(self, fd: int) -> None:
        """Release a post-flock failure without changing its primary error."""
        parent_fd = self._parent_fd
        self._parent_fd = None
        remove_created = self._preserve_provenance and self._created
        self._created = False
        self._discard_created = False
        if remove_created and parent_fd is not None:
            try:
                current = os.stat(self._path.name, dir_fd=parent_fd, follow_symlinks=False)
                held = os.fstat(fd)
                if (current.st_dev, current.st_ino) == (held.st_dev, held.st_ino):
                    os.unlink(self._path.name, dir_fd=parent_fd)
            except BaseException:
                pass
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except BaseException:
            pass
        try:
            os.close(fd)
        except BaseException:
            pass
        if parent_fd is not None:
            try:
                os.close(parent_fd)
            except BaseException:
                pass

    @property
    def directory_path(self) -> Path:
        """Return the acquired lock's descriptor-bound cache-directory path."""
        if self._parent_fd is None:
            raise RuntimeError("Forge worker lock is not acquired")
        return Path(f"/proc/self/fd/{self._parent_fd}")

    @property
    def directory_identity(self) -> tuple[int, int]:
        """Return the cache generation admitted by this acquired worker fence."""
        if self._parent_fd is None:
            raise RuntimeError("Forge worker lock is not acquired")
        metadata = os.fstat(self._parent_fd)
        return metadata.st_dev, metadata.st_ino

    @property
    def directory_fd(self) -> int:
        """Expose the held cache descriptor only for descriptor-bound consumers."""
        if self._parent_fd is None:
            raise RuntimeError("Forge worker lock is not acquired")
        return self._parent_fd

    def assert_directory(self, directory: Path) -> None:
        """Reject a pathname that no longer names this fence's cache generation."""
        metadata = os.stat(directory, follow_symlinks=False)
        if (
            not stat.S_ISDIR(metadata.st_mode)
            or (
                metadata.st_dev,
                metadata.st_ino,
            )
            != self.directory_identity
        ):
            raise OSError(f"Forge worker cache changed after lock admission: {directory}")

    def discard(self) -> None:
        """Restore absence when a provenance-preserving admission created this lock."""
        if self._preserve_provenance and self._created:
            self._discard_created = True

    def _record_owner(self, fd: int) -> None:
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        owner = json.dumps(
            {
                "contract": self._owner_contract,
                "pid": os.getpid(),
                "schema": 1,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        os.write(fd, f"{owner}\n".encode())
        os.fsync(fd)

    def acquire(self) -> None:
        """Acquire the lock, honoring the configured timeout."""
        deadline = (
            time.monotonic() + self._timeout_seconds if self._timeout_seconds is not None else None
        )
        while not self.try_acquire():
            now = time.monotonic()
            if deadline is not None and now >= deadline:
                raise TimeoutError("Timed out waiting for the Forge jobs worker lock")
            time.sleep(0.1 if deadline is None else min(0.1, deadline - now))

    def __enter__(self) -> ForgeWorkerLock:
        self.acquire()
        return self

    def release(self) -> None:
        """Release the held lock, if any."""
        fd = self._fd
        if fd is None:
            return
        parent_fd = self._parent_fd
        self._fd = None
        self._parent_fd = None
        failure: BaseException | None = None

        def capture_failure(error: BaseException) -> None:
            nonlocal failure
            if failure is None:
                failure = error

        if self._discard_created and parent_fd is not None:
            try:
                current = os.stat(self._path.name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            except BaseException as error:
                capture_failure(error)
            else:
                try:
                    held = os.fstat(fd)
                    if (current.st_dev, current.st_ino) == (held.st_dev, held.st_ino):
                        os.unlink(self._path.name, dir_fd=parent_fd)
                except BaseException as error:
                    capture_failure(error)
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except BaseException as error:
            capture_failure(error)
        try:
            os.close(fd)
        except BaseException as error:
            capture_failure(error)
        if parent_fd is not None:
            try:
                os.close(parent_fd)
            except BaseException as error:
                capture_failure(error)
        if failure is not None:
            raise failure

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exc_type, exc_value, traceback
        self.release()


def worker_lock_path(cache_dir: Path) -> Path:
    """Return the one lock path shared by every worker and destructive maintainer."""
    return cache_dir / "forge-jobs-worker.lock"


__all__ = ["ForgeWorkerLock", "worker_lock_path"]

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
        self._fd: int | None = None
        self._parent_fd: int | None = None

    def _open(self) -> int:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        parent_fd = os.open(
            self._path.parent,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
        fd = os.open(
            self._path.name,
            os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600,
            dir_fd=parent_fd,
        )
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise OSError(f"Forge worker lock is not a regular file: {self._path}")
        os.fchmod(fd, 0o600)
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
            os.close(fd)
            assert self._parent_fd is not None
            os.close(self._parent_fd)
            self._parent_fd = None
            return False
        except OSError:
            os.close(fd)
            if self._parent_fd is not None:
                os.close(self._parent_fd)
                self._parent_fd = None
            raise
        assert self._parent_fd is not None
        current = os.stat(self._path.name, dir_fd=self._parent_fd, follow_symlinks=False)
        metadata = os.fstat(fd)
        if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
            os.close(fd)
            os.close(self._parent_fd)
            self._parent_fd = None
            raise OSError(f"Forge worker lock changed during acquisition: {self._path}")
        self._record_owner(fd)
        self._fd = fd
        return True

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
        if self._fd is None:
            return
        fcntl.flock(self._fd, fcntl.LOCK_UN)
        os.close(self._fd)
        self._fd = None
        if self._parent_fd is not None:
            os.close(self._parent_fd)
            self._parent_fd = None

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exc_type, exc_value, traceback
        self.release()


__all__ = ["ForgeWorkerLock"]

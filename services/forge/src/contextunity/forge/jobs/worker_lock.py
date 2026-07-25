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

    def __enter__(self) -> ForgeWorkerLock:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        parent_fd = os.open(
            self._path.parent,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
        try:
            fd = os.open(
                self._path.name,
                os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent_fd,
            )
        finally:
            os.close(parent_fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise OSError(f"Forge worker lock is not a regular file: {self._path}")
        os.fchmod(fd, 0o600)
        deadline = (
            time.monotonic() + self._timeout_seconds if self._timeout_seconds is not None else None
        )
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    os.close(fd)
                    raise TimeoutError("Timed out waiting for the Forge jobs worker lock")
                time.sleep(0.1 if deadline is None else min(0.1, deadline - now))
            except OSError:
                os.close(fd)
                raise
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
        self._fd = fd
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exc_type, exc_value, traceback
        if self._fd is None:
            return
        fcntl.flock(self._fd, fcntl.LOCK_UN)
        os.close(self._fd)
        self._fd = None


__all__ = ["ForgeWorkerLock"]

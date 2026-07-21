"""Private filesystem guards for the local MCP Brain lease runtime."""

from __future__ import annotations

import os
import stat
import sys
import time
from pathlib import Path
from types import TracebackType
from typing import Self, TextIO

_LOCK_TIMEOUT_SECONDS = 25.0


def require_supported_platform() -> None:
    """Reject the lease runtime explicitly where Linux process identity is unavailable."""
    if sys.platform != "linux":
        raise RuntimeError("The local MCP Brain lease runtime is supported only on Linux")


def ensure_secure_runtime_dir(runtime_dir: Path) -> None:
    """Create and validate the private per-user runtime directory."""
    require_supported_platform()
    runtime_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = runtime_dir.lstat()
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise RuntimeError(f"Local MCP runtime path is not a real directory: {runtime_dir}")
    if metadata.st_uid != os.getuid():
        raise RuntimeError(f"Local MCP runtime directory is not owned by the current user: {runtime_dir}")
    runtime_dir.chmod(0o700)


def open_secure_fd(path: Path, flags: int) -> int:
    """Open one private regular runtime file without following a final symlink."""
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    close_on_exec = getattr(os, "O_CLOEXEC", 0)
    descriptor = os.open(path, flags | no_follow | close_on_exec, 0o600)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise RuntimeError(f"Local MCP runtime path is not a regular file: {path}")
        if metadata.st_uid != os.getuid():
            raise RuntimeError(f"Local MCP runtime file is not owned by the current user: {path}")
        os.fchmod(descriptor, 0o600)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


class RuntimeLock:
    """Exclusive cross-process lock backed by one private no-follow file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._handle: TextIO | None = None

    def __enter__(self) -> Self:
        ensure_secure_runtime_dir(self._path.parent)
        descriptor = open_secure_fd(
            self._path,
            os.O_RDWR | os.O_CREAT | os.O_APPEND,
        )
        self._handle = os.fdopen(descriptor, "a+", encoding="utf-8")
        handle = self._handle
        import fcntl

        deadline = time.monotonic() + _LOCK_TIMEOUT_SECONDS
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    self._handle.close()
                    self._handle = None
                    raise RuntimeError("Timed out waiting for the local MCP Brain startup lock")
                time.sleep(0.05)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_value, traceback)
        if self._handle is None:
            return
        import fcntl

        fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        self._handle.close()
        self._handle = None


__all__ = [
    "RuntimeLock",
    "ensure_secure_runtime_dir",
    "open_secure_fd",
    "require_supported_platform",
]

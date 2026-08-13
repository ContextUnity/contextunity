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
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW


def _open_runtime_directory(runtime_dir: Path) -> int:
    if not runtime_dir.is_absolute() or ".." in runtime_dir.parts:
        raise RuntimeError("Local MCP runtime directory must be an absolute normalized path")
    descriptor = os.open(Path(runtime_dir.anchor), _DIRECTORY_FLAGS)
    try:
        for component in runtime_dir.parts[1:]:
            try:
                child = os.open(component, _DIRECTORY_FLAGS, dir_fd=descriptor)
            except FileNotFoundError:
                try:
                    os.mkdir(component, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    # A concurrent launcher won creation. Reopen through the
                    # same no-follow directory descriptor and validate below.
                    pass
                child = os.open(component, _DIRECTORY_FLAGS, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        metadata = os.fstat(descriptor)
        if metadata.st_uid != os.getuid():
            raise RuntimeError(f"Local MCP runtime directory is not owned by the current user: {runtime_dir}")
        if stat.S_IMODE(metadata.st_mode) != 0o700:
            raise RuntimeError(f"Local MCP runtime directory is not private: {runtime_dir}")
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def require_supported_platform() -> None:
    """Reject the lease runtime explicitly where Linux process identity is unavailable."""
    if sys.platform != "linux":
        raise RuntimeError("The local MCP Brain lease runtime is supported only on Linux")


def ensure_secure_runtime_dir(runtime_dir: Path) -> None:
    """Create and validate the private per-user runtime directory."""
    require_supported_platform()
    try:
        descriptor = _open_runtime_directory(runtime_dir)
    except OSError as error:
        raise RuntimeError(f"Local MCP runtime path is not a real directory: {runtime_dir}") from error
    os.close(descriptor)


def open_secure_fd(path: Path, flags: int) -> int:
    """Open one private regular runtime file without following a final symlink."""
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    close_on_exec = getattr(os, "O_CLOEXEC", 0)
    parent = _open_runtime_directory(path.parent)
    try:
        descriptor = os.open(
            path.name,
            flags | no_follow | close_on_exec,
            0o600,
            dir_fd=parent,
        )
    finally:
        os.close(parent)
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

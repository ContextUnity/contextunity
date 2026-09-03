"""Private descriptor-scoped filesystem guards for the local MCP Brain runtime."""

from __future__ import annotations

import os
import re
import stat
import sys
import time
from pathlib import Path
from types import TracebackType
from typing import Final, Self, TextIO

_LOCK_TIMEOUT_SECONDS = 25.0
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
_RUNTIME_FILE_PATTERN: Final = re.compile(
    r"^mcp-brain-[0-9a-f]{16}\.(?:json|secret|secret\.lock|lock|log)$"
    r"|^forge-mcp-[0-9a-f]{16}\.stderr\.log$"
    r"|^\.mcp-brain-[0-9a-f]{16}\.json\.[0-9]+\.[0-9a-f]{32}\.tmp$"
)
_RUNTIME_STATE_PATTERN: Final = re.compile(r"^mcp-brain-[0-9a-f]{16}\.json$")
_RUNTIME_DIRECTORY_NAMES: Final = frozenset({"mcp-admission"})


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


def _require_runtime_file_name(name: str) -> None:
    if _RUNTIME_FILE_PATTERN.fullmatch(name) is None:
        raise RuntimeError("Local MCP runtime filename is invalid")


def is_runtime_state_name(name: str) -> bool:
    """Return whether name is the only state-manifest filename shape."""
    return _RUNTIME_STATE_PATTERN.fullmatch(name) is not None


class RuntimeDirectory:
    """One validated runtime directory held open across a filesystem transaction."""

    def __init__(self, path: Path, descriptor: int) -> None:
        self._path = path
        self._descriptor: int | None = descriptor

    @classmethod
    def open(cls, path: Path) -> Self:
        require_supported_platform()
        try:
            return cls(path, _open_runtime_directory(path))
        except OSError as error:
            raise RuntimeError(f"Local MCP runtime path is not a real directory: {path}") from error

    @property
    def descriptor(self) -> int:
        if self._descriptor is None:
            raise RuntimeError("Local MCP runtime directory descriptor is closed")
        return self._descriptor

    def close(self) -> None:
        if self._descriptor is not None:
            os.close(self._descriptor)
            self._descriptor = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_value, traceback)
        self.close()

    def open_file(self, name: str, flags: int) -> int:
        """Open an allowlisted regular runtime file through this directory FD."""
        _require_runtime_file_name(name)
        descriptor = os.open(
            name,
            flags | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
            dir_fd=self.descriptor,
        )
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise RuntimeError(f"Local MCP runtime path is not a regular file: {self._path / name}")
            if metadata.st_uid != os.getuid():
                raise RuntimeError(f"Local MCP runtime file is not owned by the current user: {self._path / name}")
            os.fchmod(descriptor, 0o600)
            return descriptor
        except BaseException:
            os.close(descriptor)
            raise

    def replace_file(self, staged_name: str, target_name: str) -> None:
        """Publish one allowlisted staged file without resolving a pathname."""
        _require_runtime_file_name(staged_name)
        _require_runtime_file_name(target_name)
        os.replace(staged_name, target_name, src_dir_fd=self.descriptor, dst_dir_fd=self.descriptor)

    def unlink_file(self, name: str, *, expected_identity: tuple[int, int] | None = None) -> bool:
        """Unlink one allowlisted file, optionally only when its inode still matches."""
        _require_runtime_file_name(name)
        try:
            metadata = os.stat(name, dir_fd=self.descriptor, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if expected_identity is not None and (metadata.st_dev, metadata.st_ino) != expected_identity:
            return False
        os.unlink(name, dir_fd=self.descriptor)
        return True

    def file_identity(self, name: str) -> tuple[int, int]:
        """Return the current no-follow identity of one allowlisted runtime file."""
        _require_runtime_file_name(name)
        metadata = os.stat(name, dir_fd=self.descriptor, follow_symlinks=False)
        return metadata.st_dev, metadata.st_ino

    def open_directory(self, name: str) -> int:
        """Open one allowlisted runtime subdirectory through this descriptor."""
        if name not in _RUNTIME_DIRECTORY_NAMES:
            raise RuntimeError("Local MCP runtime directory name is invalid")
        return os.open(name, _DIRECTORY_FLAGS, dir_fd=self.descriptor)

    def stat_directory(self, name: str) -> os.stat_result:
        """Stat one allowlisted runtime subdirectory without following links."""
        if name not in _RUNTIME_DIRECTORY_NAMES:
            raise RuntimeError("Local MCP runtime directory name is invalid")
        return os.stat(name, dir_fd=self.descriptor, follow_symlinks=False)

    def remove_directory(self, name: str) -> None:
        """Remove one empty allowlisted runtime subdirectory by descriptor."""
        if name not in _RUNTIME_DIRECTORY_NAMES:
            raise RuntimeError("Local MCP runtime directory name is invalid")
        os.rmdir(name, dir_fd=self.descriptor)

    def fsync(self) -> None:
        """Persist directory-entry mutations made through this transaction FD."""
        os.fsync(self.descriptor)


def require_supported_platform() -> None:
    """Reject the lease runtime explicitly where Linux process identity is unavailable."""
    if sys.platform != "linux":
        raise RuntimeError("The local MCP Brain lease runtime is supported only on Linux")


def ensure_secure_runtime_dir(runtime_dir: Path) -> None:
    """Create and validate the private per-user runtime directory."""
    with RuntimeDirectory.open(runtime_dir):
        pass


def open_secure_fd(path: Path, flags: int) -> int:
    """Open one allowlisted private runtime file without following a final symlink."""
    with RuntimeDirectory.open(path.parent) as runtime_directory:
        return runtime_directory.open_file(path.name, flags)


class RuntimeLock:
    """Exclusive cross-process lock backed by one private descriptor-relative file."""

    def __init__(self, path: Path, *, runtime_directory: RuntimeDirectory | None = None) -> None:
        self._path = path
        self._runtime_directory = runtime_directory
        self._owned_directory: RuntimeDirectory | None = None
        self._handle: TextIO | None = None

    def __enter__(self) -> Self:
        runtime_directory = self._runtime_directory
        if runtime_directory is None:
            self._owned_directory = RuntimeDirectory.open(self._path.parent)
            runtime_directory = self._owned_directory
        descriptor = runtime_directory.open_file(
            self._path.name,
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
                    self._close_owned_directory()
                    raise RuntimeError("Timed out waiting for the local MCP Brain startup lock")
                time.sleep(0.05)

    def _close_owned_directory(self) -> None:
        if self._owned_directory is not None:
            self._owned_directory.close()
            self._owned_directory = None

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_value, traceback)
        try:
            if self._handle is not None:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
                self._handle.close()
                self._handle = None
        finally:
            self._close_owned_directory()


__all__ = [
    "RuntimeDirectory",
    "RuntimeLock",
    "ensure_secure_runtime_dir",
    "is_runtime_state_name",
    "open_secure_fd",
    "require_supported_platform",
]

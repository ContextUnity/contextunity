"""Descriptor-bound source-file capture primitives for workspace evidence."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)

_READ_CHUNK_BYTES = 64 * 1024
SnapshotCheck = Callable[[], None]


@dataclass(frozen=True)
class SourceFileMetadata:
    """Descriptor-captured source metadata."""

    mtime_ns: int
    ctime_ns: int
    size: int


@dataclass(frozen=True)
class SourceFileCapture:
    """One descriptor-bound source capture under a bounded read policy."""

    metadata: SourceFileMetadata
    digest: str | None


def _relative_parts(raw: str) -> tuple[str, ...]:
    path = PurePosixPath(raw)
    if not raw or path.is_absolute() or ".." in path.parts or "\x00" in raw:
        raise LocalEvidenceInvalidArgumentError("Snapshot path must be workspace-relative")
    return path.parts


def _identity(metadata: os.stat_result) -> tuple[int, int]:
    return metadata.st_dev, metadata.st_ino


def same_file_version(before: os.stat_result, after: os.stat_result) -> bool:
    return (
        _identity(before) == _identity(after)
        and before.st_size == after.st_size
        and before.st_mtime_ns == after.st_mtime_ns
        and before.st_ctime_ns == after.st_ctime_ns
    )


def _open_regular_file(root_fd: int, parts: tuple[str, ...]) -> int:
    directory_fd = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            next_fd = os.open(
                part,
                os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
                dir_fd=directory_fd,
            )
            os.close(directory_fd)
            directory_fd = next_fd
        file_fd = os.open(
            parts[-1],
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
            dir_fd=directory_fd,
        )
    except OSError as error:
        raise LocalEvidenceInvalidArgumentError(
            "Snapshot source must not traverse symlinks or special files"
        ) from error
    finally:
        os.close(directory_fd)
    if not stat.S_ISREG(os.fstat(file_fd).st_mode):
        os.close(file_fd)
        raise LocalEvidenceInvalidArgumentError("Snapshot source is not a regular file")
    return file_fd


def open_regular_file_chain(root_fd: int, parts: tuple[str, ...]) -> tuple[int, tuple[int, ...]]:
    """Open each component without following it and retain its identity descriptor."""
    directory_fds: list[int] = []
    parent_fd = root_fd
    file_fd = -1
    try:
        for part in parts[:-1]:
            directory_fd = os.open(
                part,
                os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
                dir_fd=parent_fd,
            )
            directory_fds.append(directory_fd)
            parent_fd = directory_fd
        file_fd = os.open(
            parts[-1],
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
            dir_fd=parent_fd,
        )
        if not stat.S_ISREG(os.fstat(file_fd).st_mode):
            os.close(file_fd)
            file_fd = -1
            raise LocalEvidenceUnavailableError("Workspace source is not a regular file")
        return file_fd, tuple(directory_fds)
    except OSError as error:
        raise LocalEvidenceUnavailableError("Workspace source is unavailable") from error
    except LocalEvidenceUnavailableError:
        raise
    finally:
        if file_fd < 0:
            for directory_fd in directory_fds:
                os.close(directory_fd)


def verify_open_route(
    root: Path,
    root_fd: int,
    parts: tuple[str, ...],
    directory_fds: tuple[int, ...],
    file_fd: int,
) -> None:
    """Reject source or ancestor pathname replacement after descriptor capture."""
    try:
        named_root = os.stat(root, follow_symlinks=False)
        opened_root = os.fstat(root_fd)
        if not stat.S_ISDIR(named_root.st_mode) or _identity(named_root) != _identity(opened_root):
            raise LocalEvidenceUnavailableError("Workspace root was replaced during source capture")
        parent_fd = root_fd
        for part, directory_fd in zip(parts[:-1], directory_fds, strict=True):
            named = os.stat(part, dir_fd=parent_fd, follow_symlinks=False)
            opened = os.fstat(directory_fd)
            if not stat.S_ISDIR(named.st_mode) or _identity(named) != _identity(opened):
                raise LocalEvidenceUnavailableError(
                    "Workspace source ancestor was replaced during capture"
                )
            parent_fd = directory_fd
        named_file = os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
        opened_file = os.fstat(file_fd)
        if not stat.S_ISREG(named_file.st_mode) or _identity(named_file) != _identity(opened_file):
            raise LocalEvidenceUnavailableError("Workspace source was replaced during capture")
    except OSError as error:
        raise LocalEvidenceUnavailableError("Workspace source route is unavailable") from error


def file_digest(
    root: Path,
    raw: str,
    *,
    max_file_bytes: int,
    remaining_total_bytes: int,
    expected_metadata: SourceFileMetadata | None = None,
    check: SnapshotCheck | None = None,
) -> SourceFileCapture:
    """Capture metadata and, only when needed, hash one exact rooted descriptor."""
    if max_file_bytes <= 0 or remaining_total_bytes < 0:
        raise LocalEvidenceInvalidArgumentError("Source capture bounds are invalid")
    parts = _relative_parts(raw)
    root_fd = -1
    file_fd = -1
    directory_fds: tuple[int, ...] = ()
    try:
        root_fd = os.open(
            root,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
        if not stat.S_ISDIR(os.fstat(root_fd).st_mode):
            raise LocalEvidenceUnavailableError("Workspace root is unavailable")
        file_fd, directory_fds = open_regular_file_chain(root_fd, parts)
        before = os.fstat(file_fd)
        metadata = SourceFileMetadata(
            mtime_ns=before.st_mtime_ns,
            ctime_ns=before.st_ctime_ns,
            size=before.st_size,
        )
        digest: str | None = None
        if metadata != expected_metadata:
            hasher = hashlib.sha256()
            consumed = 0
            allowed = min(max_file_bytes, remaining_total_bytes)
            while True:
                if check is not None:
                    check()
                chunk = os.read(file_fd, min(_READ_CHUNK_BYTES, allowed - consumed + 1))
                if not chunk:
                    break
                if consumed + len(chunk) > allowed:
                    raise LocalEvidenceUnavailableError("Workspace source exceeds its byte bound")
                hasher.update(chunk)
                consumed += len(chunk)
            if consumed != before.st_size:
                raise LocalEvidenceUnavailableError("Workspace source changed during capture")
            digest = hasher.hexdigest()
        if check is not None:
            check()
        after = os.fstat(file_fd)
        if not same_file_version(before, after):
            raise LocalEvidenceUnavailableError("Workspace source changed during capture")
        verify_open_route(root, root_fd, parts, directory_fds, file_fd)
        return SourceFileCapture(metadata=metadata, digest=digest)
    except OSError as error:
        raise LocalEvidenceUnavailableError("Workspace source is unavailable") from error
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        for directory_fd in directory_fds:
            os.close(directory_fd)
        if root_fd >= 0:
            os.close(root_fd)


__all__ = [
    "SourceFileCapture",
    "SourceFileMetadata",
    "_READ_CHUNK_BYTES",
    "_open_regular_file",
    "_relative_parts",
    "file_digest",
    "open_regular_file_chain",
    "same_file_version",
    "verify_open_route",
]

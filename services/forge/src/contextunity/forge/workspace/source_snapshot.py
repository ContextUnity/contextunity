"""Descriptor-bound bounded snapshots for checkout-backed workspace tools."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)

_READ_CHUNK_BYTES = 64 * 1024


@dataclass(frozen=True)
class SourceSnapshot:
    """One owner-only ephemeral tree containing descriptor-validated source bytes."""

    root: Path
    paths: tuple[Path, ...]
    total_bytes: int
    corpus_hash: str


def _relative_parts(raw: str) -> tuple[str, ...]:
    path = PurePosixPath(raw)
    if not raw or path.is_absolute() or ".." in path.parts or "\x00" in raw:
        raise LocalEvidenceInvalidArgumentError("Snapshot path must be workspace-relative")
    return path.parts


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


def _copy_bounded(
    source_fd: int,
    destination: Path,
    *,
    max_file_bytes: int,
    remaining_total_bytes: int,
) -> int:
    allowed = min(max_file_bytes, remaining_total_bytes)
    consumed = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination_fd = os.open(
        destination,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
        0o600,
    )
    try:
        while True:
            chunk = os.read(source_fd, min(_READ_CHUNK_BYTES, allowed - consumed + 1))
            if not chunk:
                return consumed
            if consumed + len(chunk) > allowed:
                raise LocalEvidenceUnavailableError("Workspace source exceeds its byte bound")
            view = memoryview(chunk)
            while view:
                written = os.write(destination_fd, view)
                view = view[written:]
            consumed += len(chunk)
    finally:
        os.close(destination_fd)


@contextmanager
def source_snapshot(
    root: Path,
    relative_paths: Iterable[str],
    *,
    cache_dir: Path,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
) -> Generator[SourceSnapshot]:
    """Copy bounded regular files through one no-follow root capability."""
    paths = tuple(dict.fromkeys(relative_paths))
    if len(paths) > max_files:
        raise LocalEvidenceUnavailableError("Workspace source exceeds its file bound")
    if min(max_files, max_file_bytes, max_total_bytes) <= 0:
        raise LocalEvidenceInvalidArgumentError("Snapshot bounds must be positive")
    if cache_dir.is_symlink():
        raise LocalEvidenceInvalidArgumentError("Snapshot cache must not use symlinks")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.chmod(0o700)
    temporary = Path(tempfile.mkdtemp(prefix=".source-snapshot.", dir=cache_dir))
    temporary.chmod(0o700)
    root_fd: int | None = None
    try:
        root_fd = os.open(
            root,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
        copied: list[Path] = []
        consumed = 0
        for raw in paths:
            parts = _relative_parts(raw)
            source_fd = _open_regular_file(root_fd, parts)
            try:
                target = temporary.joinpath(*parts)
                consumed += _copy_bounded(
                    source_fd,
                    target,
                    max_file_bytes=max_file_bytes,
                    remaining_total_bytes=max_total_bytes - consumed,
                )
                copied.append(target)
            finally:
                os.close(source_fd)
        digest = hashlib.sha256()
        for path in copied:
            digest.update(path.relative_to(temporary).as_posix().encode())
            digest.update(b"\0")
            with path.open("rb") as handle:
                while chunk := handle.read(_READ_CHUNK_BYTES):
                    digest.update(chunk)
            digest.update(b"\0")
        yield SourceSnapshot(
            root=temporary,
            paths=tuple(copied),
            total_bytes=consumed,
            corpus_hash=digest.hexdigest(),
        )
    finally:
        if root_fd is not None:
            os.close(root_fd)
        shutil.rmtree(temporary, ignore_errors=True)


__all__ = ["SourceSnapshot", "source_snapshot"]

"""Descriptor-bound bounded snapshots for checkout-backed workspace tools."""

from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import stat
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Protocol

from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.source_descriptor import (
    _READ_CHUNK_BYTES,
    SourceFileMetadata,
    _relative_parts,
    open_regular_file_chain,
    same_file_version,
    verify_open_route,
)

SnapshotCheck = Callable[[], None]


class _Hash(Protocol):
    def update(self, data: bytes, /) -> None: ...


@dataclass(frozen=True)
class SourceFileInfo:
    """Raw source facts captured while copying one trusted source descriptor."""

    digest: str
    lines: int


@dataclass(frozen=True)
class SourceSnapshot:
    """One owner-only ephemeral tree containing descriptor-validated source bytes."""

    root: Path
    paths: tuple[Path, ...]
    total_bytes: int
    corpus_hash: str
    inherited_fds: tuple[int, ...]
    file_metadata: Mapping[str, SourceFileMetadata]
    source_info: Mapping[str, SourceFileInfo] = field(default_factory=lambda: MappingProxyType({}))


def file_digest(path: Path, *, check: SnapshotCheck | None = None) -> tuple[str, int]:
    """Return the canonical raw SHA256 and source line count for one file."""
    digest = hashlib.sha256()
    line_breaks = 0
    consumed = 0
    ended_with_newline = False
    descriptor = -1
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise LocalEvidenceUnavailableError("Snapshot digest source is not a regular file")
        while True:
            if check is not None:
                check()
            chunk = os.read(descriptor, _READ_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
            consumed += len(chunk)
            line_breaks += chunk.count(b"\n")
            ended_with_newline = chunk.endswith(b"\n")
    except OSError as error:
        raise LocalEvidenceUnavailableError("Snapshot digest source is unavailable") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    source_lines = line_breaks + int(consumed > 0 and not ended_with_newline)
    return digest.hexdigest(), max(source_lines, 1)


def _cache_identity(metadata: os.stat_result) -> tuple[int, int]:
    return metadata.st_dev, metadata.st_ino


def _cache_directory_matches(cache_dir: Path, descriptor: int) -> bool:
    """Return whether the cache pathname still names its admitted directory."""
    try:
        named = os.stat(cache_dir, follow_symlinks=False)
        opened = os.fstat(descriptor)
    except OSError:
        return False
    return (
        stat.S_ISDIR(named.st_mode)
        and stat.S_ISDIR(opened.st_mode)
        and opened.st_uid == os.getuid()
        and opened.st_mode & 0o077 == 0
        and _cache_identity(named) == _cache_identity(opened)
    )


def _open_cache_directory(cache_dir: Path) -> int:
    """Admit one owner-only cache directory through a no-follow descriptor."""
    try:
        try:
            os.mkdir(cache_dir, mode=0o700)
        except FileExistsError:
            pass
        descriptor = os.open(
            cache_dir,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
    except OSError as error:
        raise LocalEvidenceUnavailableError("Snapshot cache is unavailable") from error
    if _cache_directory_matches(cache_dir, descriptor):
        return descriptor
    os.close(descriptor)
    raise LocalEvidenceUnavailableError("Snapshot cache is unsafe or was replaced during admission")


def _open_staging_directory(cache_fd: int, name: str) -> int:
    """Create one owner-only staging directory beneath an admitted cache."""
    descriptor = -1
    created = False
    try:
        os.mkdir(name, mode=0o700, dir_fd=cache_fd)
        created = True
        descriptor = os.open(
            name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
            dir_fd=cache_fd,
        )
        named = os.stat(name, dir_fd=cache_fd, follow_symlinks=False)
        opened = os.fstat(descriptor)
    except OSError as error:
        if descriptor >= 0:
            os.close(descriptor)
        if created:
            shutil.rmtree(name, dir_fd=cache_fd, ignore_errors=True)
        raise LocalEvidenceUnavailableError("Snapshot staging directory is unavailable") from error
    if (
        stat.S_ISDIR(opened.st_mode)
        and opened.st_uid == os.getuid()
        and opened.st_mode & 0o077 == 0
        and _cache_identity(named) == _cache_identity(opened)
    ):
        return descriptor
    os.close(descriptor)
    raise LocalEvidenceUnavailableError("Snapshot staging directory is unsafe or was replaced")


def _open_destination_file(stage_fd: int, parts: tuple[str, ...]) -> int:
    """Create one no-follow output file below the staging descriptor."""
    directory_fd = os.dup(stage_fd)
    try:
        for part in parts[:-1]:
            try:
                os.mkdir(part, mode=0o700, dir_fd=directory_fd)
            except FileExistsError:
                pass
            next_fd = os.open(
                part,
                os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
                dir_fd=directory_fd,
            )
            metadata = os.fstat(next_fd)
            if (
                not stat.S_ISDIR(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or metadata.st_mode & 0o077 != 0
            ):
                os.close(next_fd)
                raise LocalEvidenceUnavailableError("Snapshot staging directory is unsafe")
            os.close(directory_fd)
            directory_fd = next_fd
        return os.open(
            parts[-1],
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory_fd,
        )
    except OSError as error:
        raise LocalEvidenceUnavailableError("Snapshot destination is unavailable") from error
    finally:
        os.close(directory_fd)


def _copy_bounded(
    source_fd: int,
    destination_fd: int,
    *,
    max_file_bytes: int,
    remaining_total_bytes: int,
    corpus_digest: _Hash,
    check: SnapshotCheck | None = None,
) -> tuple[SourceFileInfo, int]:
    if check is not None:
        check()
    allowed = min(max_file_bytes, remaining_total_bytes)
    consumed = 0
    source_digest = hashlib.sha256()
    line_breaks = 0
    ended_with_newline = False
    try:
        while True:
            if check is not None:
                check()
            chunk = os.read(source_fd, min(_READ_CHUNK_BYTES, allowed - consumed + 1))
            if not chunk:
                break
            if check is not None:
                check()
            if consumed + len(chunk) > allowed:
                raise LocalEvidenceUnavailableError("Workspace source exceeds its byte bound")
            corpus_digest.update(chunk)
            source_digest.update(chunk)
            line_breaks += chunk.count(b"\n")
            ended_with_newline = chunk.endswith(b"\n")
            view = memoryview(chunk)
            while view:
                if check is not None:
                    check()
                written = os.write(destination_fd, view)
                if written <= 0:
                    raise LocalEvidenceUnavailableError("Snapshot destination write was incomplete")
                view = view[written:]
            consumed += len(chunk)
    finally:
        os.close(destination_fd)
    source_lines = line_breaks + int(consumed > 0 and not ended_with_newline)
    return SourceFileInfo(digest=source_digest.hexdigest(), lines=max(source_lines, 1)), consumed


def _cleanup_staging_directory(cache_fd: int, stage_fd: int, name: str) -> None:
    """Remove only the staging inode created through the admitted cache descriptor."""
    try:
        named = os.stat(name, dir_fd=cache_fd, follow_symlinks=False)
        opened = os.fstat(stage_fd)
    except OSError as error:
        raise LocalEvidenceUnavailableError(
            "Snapshot staging directory is unavailable during cleanup"
        ) from error
    if _cache_identity(named) != _cache_identity(opened):
        raise LocalEvidenceUnavailableError(
            "Snapshot staging directory was replaced before cleanup"
        )
    try:
        shutil.rmtree(name, dir_fd=cache_fd)
    except OSError as error:
        raise LocalEvidenceUnavailableError("Snapshot staging cleanup failed") from error


@contextmanager
def source_snapshot(
    root: Path,
    relative_paths: Iterable[str],
    *,
    cache_dir: Path,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
    check: SnapshotCheck | None = None,
) -> Generator[SourceSnapshot]:
    """Copy bounded regular files through one no-follow root capability."""
    if check is not None:
        check()
    paths = tuple(dict.fromkeys(relative_paths))
    if len(paths) > max_files:
        raise LocalEvidenceUnavailableError("Workspace source exceeds its file bound")
    if min(max_files, max_file_bytes, max_total_bytes) <= 0:
        raise LocalEvidenceInvalidArgumentError("Snapshot bounds must be positive")
    cache_fd = -1
    stage_fd = -1
    root_fd: int | None = None
    staging_name: str | None = None
    try:
        cache_fd = _open_cache_directory(cache_dir)
        if check is not None:
            check()
        if not _cache_directory_matches(cache_dir, cache_fd):
            raise LocalEvidenceUnavailableError("Snapshot cache was replaced before staging")
        staging_name = f".source-snapshot.{secrets.token_hex(16)}"
        stage_fd = _open_staging_directory(cache_fd, staging_name)
        if check is not None:
            check()
        if not _cache_directory_matches(cache_dir, cache_fd):
            raise LocalEvidenceUnavailableError("Snapshot cache was replaced after staging")
        if check is not None:
            check()
        try:
            root_fd = os.open(
                root,
                os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
            )
        except OSError as error:
            raise LocalEvidenceUnavailableError("Workspace root is unavailable") from error
        copied: list[Path] = []
        file_metadata: dict[str, SourceFileMetadata] = {}
        source_info: dict[str, SourceFileInfo] = {}
        consumed = 0
        digest = hashlib.sha256()
        for raw in paths:
            if check is not None:
                check()
            parts = _relative_parts(raw)
            source_fd = -1
            directory_fds: tuple[int, ...] = ()
            try:
                try:
                    source_fd, directory_fds = open_regular_file_chain(root_fd, parts)
                except LocalEvidenceUnavailableError as error:
                    raise LocalEvidenceInvalidArgumentError(
                        "Snapshot source must not traverse symlinks or special files"
                    ) from error
                source_metadata = os.fstat(source_fd)
                relative = PurePosixPath(*parts).as_posix()
                destination_fd = _open_destination_file(stage_fd, parts)
                digest.update(relative.encode())
                digest.update(b"\0")
                captured, copied_bytes = _copy_bounded(
                    source_fd,
                    destination_fd,
                    max_file_bytes=max_file_bytes,
                    remaining_total_bytes=max_total_bytes - consumed,
                    corpus_digest=digest,
                    check=check,
                )
                consumed += copied_bytes
                if check is not None:
                    check()
                verify_open_route(root, root_fd, parts, directory_fds, source_fd)
                if not same_file_version(source_metadata, os.fstat(source_fd)):
                    raise LocalEvidenceUnavailableError("Workspace source changed during snapshot")
                digest.update(b"\0")
                if not _cache_directory_matches(cache_dir, cache_fd):
                    raise LocalEvidenceUnavailableError("Snapshot cache was replaced while copying")
                if check is not None:
                    check()
                if not same_file_version(source_metadata, os.fstat(source_fd)):
                    raise LocalEvidenceUnavailableError("Workspace source changed during snapshot")
                verify_open_route(root, root_fd, parts, directory_fds, source_fd)
                file_metadata[relative] = SourceFileMetadata(
                    mtime_ns=source_metadata.st_mtime_ns,
                    ctime_ns=source_metadata.st_ctime_ns,
                    size=source_metadata.st_size,
                )
                source_info[relative] = captured
                copied.append(Path(f"/proc/self/fd/{stage_fd}").joinpath(*parts))
            finally:
                if source_fd >= 0:
                    os.close(source_fd)
                for directory_fd in directory_fds:
                    os.close(directory_fd)
        yield SourceSnapshot(
            root=Path(f"/proc/self/fd/{stage_fd}"),
            paths=tuple(copied),
            total_bytes=consumed,
            corpus_hash=digest.hexdigest(),
            inherited_fds=(stage_fd,),
            file_metadata=file_metadata,
            source_info=MappingProxyType(source_info),
        )
    finally:
        if root_fd is not None:
            os.close(root_fd)
        if stage_fd >= 0 and cache_fd >= 0 and staging_name is not None:
            try:
                _cleanup_staging_directory(cache_fd, stage_fd, staging_name)
            finally:
                os.close(stage_fd)
        if cache_fd >= 0:
            os.close(cache_fd)


__all__ = [
    "SourceFileInfo",
    "SourceFileMetadata",
    "SourceSnapshot",
    "file_digest",
    "source_snapshot",
]

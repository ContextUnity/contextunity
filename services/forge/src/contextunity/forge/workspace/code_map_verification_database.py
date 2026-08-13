"""Descriptor-bound Code Map database access and generation identities."""

from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from .exceptions import LocalEvidenceUnavailableError
from .identity import LocalWorkspace

DATABASE_NAME = "code-map.sqlite"
RECEIPT_NAME = "code-map-verification-receipt"
LOCK_NAME = "code-map-verification-lock"
TEMP_RECEIPT_PREFIX = f".{RECEIPT_NAME}."
OWNER_ONLY_MODE = 0o600


@dataclass(frozen=True, slots=True)
class DatabaseGeneration:
    device: int
    inode: int
    size: int
    ctime_ns: int


@dataclass(frozen=True, slots=True)
class DatabaseCommitments:
    """Exact metadata commitments verified in the SQLite read snapshot."""

    schema_version: str
    index_version: str
    root: str
    corpus_hash: str
    worktree_fingerprint: str
    extraction_version: str
    semantic_inventory_digest: str
    semantic_inventory_counts: str
    file_extraction_inventory_digest: str
    file_extraction_inventory_counts: str
    search_projection_digest: str
    search_projection_count: str
    publication_commitment: str


@dataclass(frozen=True, slots=True)
class VerifiedGeneration:
    workspace_id: str
    source_revision: tuple[str, str]
    database_generation: DatabaseGeneration
    commitments: DatabaseCommitments
    source_current: bool

    @property
    def corpus_hash(self) -> str:
        return self.commitments.corpus_hash


_ACTIVE_GENERATION: ContextVar[VerifiedGeneration | None] = ContextVar(
    "active_code_map_generation", default=None
)


def _generation(status: os.stat_result) -> DatabaseGeneration:
    return DatabaseGeneration(status.st_dev, status.st_ino, status.st_size, status.st_ctime_ns)


def database_generation(database: Path) -> DatabaseGeneration:
    """Return a no-follow file identity for callers that only hold a database path."""
    try:
        descriptor = os.open(database, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError as error:
        raise LocalEvidenceUnavailableError("Code Map database is missing") from error
    except OSError as error:
        raise LocalEvidenceUnavailableError("Code Map database is unavailable") from error
    try:
        status = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if (
        not stat.S_ISREG(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) & 0o022
    ):
        raise LocalEvidenceUnavailableError("Code Map database is unsafe")
    return _generation(status)


def active_generation(workspace: LocalWorkspace) -> VerifiedGeneration | None:
    generation = _ACTIVE_GENERATION.get()
    if generation is None or generation.workspace_id != workspace.workspace_id:
        return None
    return generation


def activate(generation: VerifiedGeneration) -> object:
    return _ACTIVE_GENERATION.set(generation)


def deactivate(token: object) -> None:
    _ACTIVE_GENERATION.reset(token)  # type: ignore[arg-type]


def open_cache_directory(workspace: LocalWorkspace) -> int:
    """Open only the admission-owned cache directory, never a replacement link."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    try:
        descriptor = os.open(workspace.cache_dir, flags)
    except OSError as error:
        raise LocalEvidenceUnavailableError("Code Map verification cache is unavailable") from error
    status = os.fstat(descriptor)
    if (
        not stat.S_ISDIR(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) & 0o022
    ):
        os.close(descriptor)
        raise LocalEvidenceUnavailableError("Code Map verification cache is unsafe")
    return descriptor


def open_owned_file(directory: int, name: str, flags: int, mode: int = OWNER_ONLY_MODE) -> int:
    """Open a regular owner-only receipt or lock through the trusted directory FD."""
    descriptor = os.open(name, flags | os.O_CLOEXEC | os.O_NOFOLLOW, mode, dir_fd=directory)
    status = os.fstat(descriptor)
    if (
        not stat.S_ISREG(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) != OWNER_ONLY_MODE
    ):
        os.close(descriptor)
        raise LocalEvidenceUnavailableError("Code Map verification receipt is unsafe")
    return descriptor


def open_database_file(
    directory: int, expected: DatabaseGeneration | None
) -> tuple[int, DatabaseGeneration]:
    """Open the exact database through the trusted cache FD and bind its identity."""
    try:
        descriptor = os.open(
            DATABASE_NAME, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=directory
        )
    except FileNotFoundError as error:
        raise LocalEvidenceUnavailableError("Code Map database is missing") from error
    except OSError as error:
        raise LocalEvidenceUnavailableError("Code Map database is unavailable") from error
    status = os.fstat(descriptor)
    if (
        not stat.S_ISREG(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) & 0o022
    ):
        os.close(descriptor)
        raise LocalEvidenceUnavailableError("Code Map database is unsafe")
    generation = _generation(status)
    if expected is not None and generation != expected:
        os.close(descriptor)
        raise LocalEvidenceUnavailableError("Code Map database generation changed")
    return descriptor, generation


def database_generation_for_workspace(workspace: LocalWorkspace) -> DatabaseGeneration:
    """Return the database identity only after validating the owning cache directory."""
    directory = open_cache_directory(workspace)
    descriptor = -1
    try:
        descriptor, generation = open_database_file(directory, None)
        return generation
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory)


@contextmanager
def database_connection(
    workspace: LocalWorkspace, *, expected: DatabaseGeneration | None = None
) -> Generator[tuple[sqlite3.Connection, DatabaseGeneration], None, None]:
    """Yield a read-only SQLite connection anchored to one verified database FD."""
    directory = open_cache_directory(workspace)
    descriptor = -1
    connection: sqlite3.Connection | None = None
    try:
        descriptor, generation = open_database_file(directory, expected)
        connection = sqlite3.connect(f"file:/proc/self/fd/{descriptor}?mode=ro", uri=True)
        yield connection, generation
        if _generation(os.fstat(descriptor)) != generation:
            raise LocalEvidenceUnavailableError("Code Map database changed during use")
    finally:
        if connection is not None:
            connection.close()
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory)

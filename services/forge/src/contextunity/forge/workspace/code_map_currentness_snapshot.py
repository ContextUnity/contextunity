"""Descriptor-independent currentness checks for Code Map snapshots."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from contextunity.forge.workspace.source_snapshot import source_snapshot

from .code_map import index_inventory
from .code_map.index_model import (
    MAX_SOURCE_BYTES,
    MAX_SOURCE_FILES,
    corpus_hash,
    discover_source_files,
    worktree_fingerprint,
)
from .code_map.index_schema import SCHEMA_VERSION
from .code_map.index_types import JsonObject
from .contracts import CodeMapIndexState
from .identity import LocalWorkspace

MAX_CODE_MAP_FILE_BYTES = 8 * 1024 * 1024
_QUERY_PROGRESS_OPCODES = 1_000


def metadata(connection: sqlite3.Connection, key: str) -> str | None:
    """Read one persisted metadata value from the already-open snapshot."""
    row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def current(
    database: Path,
    digest: str | None,
    version: str,
    root: Path,
    git_fingerprint: str | None,
    *,
    check: Callable[[], None] | None = None,
    progress: Callable[[], int] | None = None,
) -> JsonObject | None:
    """Return snapshot evidence only when its metadata matches the source revision."""
    if not database.is_file():
        return None
    try:
        with closing(sqlite3.connect(database)) as connection, connection:
            if progress is not None:
                connection.set_progress_handler(progress, _QUERY_PROGRESS_OPCODES)
            try:
                result, _state = current_in_snapshot(
                    connection,
                    digest=digest,
                    version=version,
                    root=root,
                    git_fingerprint=git_fingerprint,
                    check=check,
                )
                return result
            finally:
                if progress is not None:
                    connection.set_progress_handler(None, 0)
    except sqlite3.DatabaseError:
        return None
    return None


def current_in_snapshot(
    connection: sqlite3.Connection,
    *,
    digest: str | None,
    version: str,
    root: Path,
    git_fingerprint: str | None,
    check: Callable[[], None] | None = None,
) -> tuple[JsonObject | None, CodeMapIndexState]:
    """Validate one immutable SQLite read snapshot against a captured source revision."""
    if check is not None:
        check()
    if not index_inventory.canonical_schema_valid(connection):
        if check is not None:
            check()
        return None, "invalid"
    stored_digest = metadata(connection, "corpus_hash")
    fingerprint_matches = (
        metadata(connection, "worktree_fingerprint") == git_fingerprint
        if git_fingerprint is not None
        else stored_digest == digest
    )
    if metadata(connection, "schema_version") != SCHEMA_VERSION:
        return None, "invalid"
    if not fingerprint_matches:
        return None, "stale"
    if not (
        stored_digest is not None
        and metadata(connection, "index_version") == version
        and metadata(connection, "root") == str(root)
        and metadata(connection, index_inventory.SEMANTIC_INVENTORY_DIGEST_METADATA_KEY) is not None
        and metadata(connection, index_inventory.SEMANTIC_INVENTORY_COUNTS_METADATA_KEY) is not None
        and metadata(connection, index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY)
        is not None
        and metadata(connection, index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY)
        is not None
    ):
        return None, "stale"
    if not index_inventory.persisted_inventory_metadata_valid(connection, check=check):
        return None, "invalid"
    result = {
        "status": "unchanged",
        "corpus_hash": stored_digest,
        "semantic_inventory": index_inventory.semantic_inventory(connection),
        **index_inventory.counts(connection),
    }
    if check is not None:
        check()
    return result, "current"


def source_revision(
    root: Path,
    database: Path,
    *,
    check: Callable[[], None] | None = None,
) -> tuple[str, str]:
    """Capture one source revision without trusting filesystem timestamps."""
    if check is not None:
        check()
    root = root.resolve()
    git_fingerprint = worktree_fingerprint(root, check=check)
    if git_fingerprint is not None:
        if check is not None:
            check()
        return "worktree", git_fingerprint
    inventory = discover_source_files(root, check=check)
    relative_paths = [path.relative_to(root).as_posix() for path in inventory.paths]
    database.parent.mkdir(parents=True, exist_ok=True)
    with source_snapshot(
        root,
        relative_paths,
        cache_dir=database.parent,
        max_files=MAX_SOURCE_FILES,
        max_file_bytes=MAX_CODE_MAP_FILE_BYTES,
        max_total_bytes=MAX_SOURCE_BYTES,
        check=check,
    ) as snapshot:
        digest = corpus_hash(snapshot.root, snapshot.paths, check=check)
    if check is not None:
        check()
    return "corpus", digest


def is_current(
    root: Path,
    database: Path,
    *,
    check: Callable[[], None] | None = None,
    progress: Callable[[], int] | None = None,
) -> bool:
    """Return whether a complete database matches the current source corpus."""
    if check is not None:
        check()
    revision_kind, revision = source_revision(root, database, check=check)
    root = root.resolve()
    return (
        current(
            database,
            None if revision_kind == "worktree" else revision,
            index_inventory.INDEX_VERSION,
            root,
            revision if revision_kind == "worktree" else None,
            check=check,
            progress=progress,
        )
        is not None
    )


def index_database(workspace: LocalWorkspace) -> Path:
    """Return the disposable, user-cache SQLite database for one worktree."""
    return workspace.cache_dir / "code-map.sqlite"


__all__ = [
    "MAX_CODE_MAP_FILE_BYTES",
    "current",
    "current_in_snapshot",
    "index_database",
    "is_current",
    "metadata",
    "source_revision",
]

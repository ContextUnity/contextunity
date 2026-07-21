# ruff: noqa: E501
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

from contextunity.forge.workspace.source_snapshot import source_snapshot

from .index_extract import extract, is_generated_path, is_test_path
from .index_model import (
    LANGUAGES,
    MAX_SOURCE_BYTES,
    MAX_SOURCE_FILES,
    SCHEMA,
    SCHEMA_VERSION,
    corpus_hash,
    discover_source_files,
    index_version,
    insert_facts,
    metadata,
    worktree_fingerprint,
)
from .index_quality import quality_snapshot
from .index_types import JsonObject

DEFAULT_DATABASE = Path("docs/generated/code-map.sqlite")
_MAX_CODE_MAP_FILE_BYTES = 8 * 1024 * 1024


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(64 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def database_path(root: Path) -> Path:
    return root / DEFAULT_DATABASE


def counts(connection: sqlite3.Connection) -> JsonObject:
    languages = {
        str(language): int(count)
        for language, count in connection.execute(
            "SELECT language, count(*) FROM files GROUP BY language ORDER BY language"
        )
    }
    return {
        "files": int(connection.execute("SELECT count(*) FROM files").fetchone()[0]),
        "nodes": int(connection.execute("SELECT count(*) FROM nodes").fetchone()[0]),
        "edges": int(connection.execute("SELECT count(*) FROM edges").fetchone()[0]),
        "rpcs": int(
            connection.execute("SELECT count(*) FROM nodes WHERE kind = 'rpc'").fetchone()[0]
        ),
        "parse_errors": int(connection.execute("SELECT count(*) FROM errors").fetchone()[0]),
        "excluded_files": int(metadata(connection, "excluded_files") or 0),
        "pruned_directories": int(metadata(connection, "pruned_directories") or 0),
        "languages": languages,
    }


def _current(
    database: Path,
    digest: str | None,
    version: str,
    root: Path,
    git_fingerprint: str | None,
) -> JsonObject | None:
    if not database.is_file():
        return None
    try:
        with sqlite3.connect(database) as connection:
            stored_digest = metadata(connection, "corpus_hash")
            fingerprint_matches = (
                metadata(connection, "worktree_fingerprint") == git_fingerprint
                if git_fingerprint is not None
                else stored_digest == digest
            )
            if (
                fingerprint_matches
                and stored_digest is not None
                and metadata(connection, "index_version") == version
                and metadata(connection, "root") == str(root)
            ):
                return {"status": "unchanged", "corpus_hash": stored_digest, **counts(connection)}
    except sqlite3.DatabaseError:
        return None
    return None


def is_current(root: Path, database: Path) -> bool:
    """Return whether a complete database matches the current source corpus."""
    root = root.resolve()
    git_fingerprint = worktree_fingerprint(root)
    if git_fingerprint is not None:
        return _current(database, None, index_version(), root, git_fingerprint) is not None
    inventory = discover_source_files(root)
    relative_paths = [path.relative_to(root).as_posix() for path in inventory.paths]
    database.parent.mkdir(parents=True, exist_ok=True)
    with source_snapshot(
        root,
        relative_paths,
        cache_dir=database.parent,
        max_files=MAX_SOURCE_FILES,
        max_file_bytes=_MAX_CODE_MAP_FILE_BYTES,
        max_total_bytes=MAX_SOURCE_BYTES,
    ) as snapshot:
        digest = corpus_hash(snapshot.root, snapshot.paths)
    return _current(database, digest, index_version(), root, None) is not None


def build(root: Path, database: Path | None = None, force: bool = False) -> JsonObject:
    root = root.resolve()
    database = (database or database_path(root)).resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    initial_git_fingerprint = worktree_fingerprint(root)
    inventory = discover_source_files(root)
    relative_paths = [path.relative_to(root).as_posix() for path in inventory.paths]
    version = index_version()
    with source_snapshot(
        root,
        relative_paths,
        cache_dir=database.parent,
        max_files=MAX_SOURCE_FILES,
        max_file_bytes=_MAX_CODE_MAP_FILE_BYTES,
        max_total_bytes=MAX_SOURCE_BYTES,
    ) as snapshot:
        digest = corpus_hash(snapshot.root, snapshot.paths)
        if not force and (
            current := _current(database, digest, version, root, initial_git_fingerprint)
        ):
            return current

        facts = extract(snapshot.root, list(snapshot.paths))
        with tempfile.NamedTemporaryFile(
            dir=database.parent,
            prefix=f".{database.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
        connection = sqlite3.connect(temporary)
        try:
            connection.executescript(SCHEMA)
            rows: list[tuple[str, str, str, bool, bool]] = []
            for path in snapshot.paths:
                relative = path.relative_to(snapshot.root).as_posix()
                language = LANGUAGES[path.suffix.lower()]
                rows.append(
                    (
                        relative,
                        _file_digest(path),
                        language,
                        is_test_path(relative),
                        is_generated_path(relative),
                    )
                )
            connection.executemany("INSERT INTO files VALUES (?, ?, ?, ?, ?)", rows)
            insert_facts(connection, facts)
            quality = quality_snapshot(
                connection,
                excluded_files=inventory.excluded_files,
                pruned_directories=inventory.pruned_directories,
            )
            connection.executemany(
                "INSERT INTO metadata VALUES (?, ?)",
                (
                    ("corpus_hash", digest),
                    ("index_version", version),
                    ("schema_version", SCHEMA_VERSION),
                    ("root", str(root)),
                    ("worktree_fingerprint", initial_git_fingerprint or ""),
                    ("excluded_files", str(inventory.excluded_files)),
                    ("pruned_directories", str(inventory.pruned_directories)),
                    ("quality", json.dumps(quality, sort_keys=True, separators=(",", ":"))),
                ),
            )
            final_git_fingerprint = worktree_fingerprint(root)
            if final_git_fingerprint != initial_git_fingerprint:
                raise RuntimeError("Code Map source changed during rebuild")
            connection.commit()
        except BaseException:
            connection.close()
            temporary.unlink(missing_ok=True)
            raise
        connection.close()
        temporary.replace(database)
    with sqlite3.connect(database) as complete:
        return {"status": "rebuilt", "corpus_hash": digest, **counts(complete)}

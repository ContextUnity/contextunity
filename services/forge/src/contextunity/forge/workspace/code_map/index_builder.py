# ruff: noqa: E501
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

from contextunity.forge.workspace.source_snapshot import source_snapshot

from .index_cache import CACHE_SCHEMA_VERSION
from .index_cache import load as load_cache
from .index_cache import rows as cache_rows
from .index_extract import extract, extraction_version, is_generated_path, is_test_path
from .index_model import (
    LANGUAGES,
    MAX_SOURCE_BYTES,
    MAX_SOURCE_FILES,
    Edge,
    Facts,
    corpus_hash,
    discover_source_files,
    index_version,
    insert_facts,
    metadata,
    worktree_fingerprint,
)
from .index_quality import quality_snapshot
from .index_schema import SCHEMA, SCHEMA_VERSION
from .index_types import JsonObject

DEFAULT_DATABASE = Path("docs/generated/code-map.sqlite")
_MAX_CODE_MAP_FILE_BYTES = 8 * 1024 * 1024


class CodeMapSourceChangedError(RuntimeError):
    """The source inventory changed while a disposable generation was built."""


def _file_digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    line_breaks = 0
    consumed = 0
    ended_with_newline = False
    with path.open("rb") as handle:
        while chunk := handle.read(64 * 1024):
            digest.update(chunk)
            consumed += len(chunk)
            line_breaks += chunk.count(b"\n")
            ended_with_newline = chunk.endswith(b"\n")
    source_lines = line_breaks + int(consumed > 0 and not ended_with_newline)
    return digest.hexdigest(), max(source_lines, 1)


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
        "logical_relations": int(connection.execute("SELECT count(*) FROM edges").fetchone()[0]),
        "raw_occurrences": int(
            connection.execute("SELECT coalesce(sum(occurrence_count), 0) FROM edges").fetchone()[0]
        ),
        "rpcs": int(
            connection.execute("SELECT count(*) FROM nodes WHERE kind = 'rpc'").fetchone()[0]
        ),
        "parse_errors": int(connection.execute("SELECT count(*) FROM errors").fetchone()[0]),
        "excluded_files": int(metadata(connection, "excluded_files") or 0),
        "pruned_directories": int(metadata(connection, "pruned_directories") or 0),
        "languages": languages,
    }


def semantic_inventory(connection: sqlite3.Connection) -> JsonObject:
    """Return an exact bounded digest of every searchable relationship projection."""
    digest = hashlib.sha256()
    inventory_counts: dict[str, int] = {}
    projections = (
        ("files", "SELECT * FROM files ORDER BY path"),
        ("nodes", "SELECT * FROM nodes ORDER BY node_id"),
        ("relations", "SELECT * FROM edge_relations ORDER BY id"),
        ("errors", "SELECT * FROM errors ORDER BY path, line, message"),
        (
            "resolution_coverage",
            "SELECT * FROM resolution_coverage ORDER BY path, line, expression",
        ),
    )
    for name, statement in projections:
        count = 0
        digest.update(name.encode())
        digest.update(b"\0")
        for row in connection.execute(statement):
            count += 1
            digest.update(json.dumps(tuple(row), separators=(",", ":")).encode())
            digest.update(b"\0")
        inventory_counts[name] = count

    connection.execute("DROP TABLE IF EXISTS temp.node_search_inventory")
    connection.execute(
        "CREATE VIRTUAL TABLE temp.node_search_inventory "
        "USING fts5vocab(main, node_search, instance)"
    )
    search_entries = 0
    digest.update(b"node_search\0")
    for row in connection.execute(
        "SELECT term, doc, col, offset FROM node_search_inventory ORDER BY term, doc"
    ):
        search_entries += 1
        digest.update(json.dumps(tuple(row), separators=(",", ":")).encode())
        digest.update(b"\0")
    inventory_counts["search_entries"] = search_entries
    return {"counts": inventory_counts, "digest": digest.hexdigest()}


def _expected_semantic_inventory(
    file_rows: list[tuple[str, str, str, bool, bool]],
    facts: Facts,
) -> JsonObject:
    """Derive the canonical projection inventory before persistence."""
    nodes = sorted(facts.nodes.values(), key=lambda item: item.id)
    node_keys = {node.id: index for index, node in enumerate(nodes, 1)}
    logical_edges: dict[tuple[str, str, str], list[Edge]] = {}
    for edge in facts.edges:
        if edge.kind == "owns" or edge.src not in node_keys or edge.dst not in node_keys:
            continue
        logical_edges.setdefault((edge.src, edge.dst, edge.kind), []).append(edge)
    relation_rows: list[tuple[object, ...]] = []
    for relation_id, ((src, dst, kind), occurrences) in enumerate(sorted(logical_edges.items()), 1):
        canonical = min(
            occurrences,
            key=lambda item: (item.path, item.line, item.evidence, item.confidence),
        )
        relation_rows.append(
            (
                relation_id,
                src,
                dst,
                kind,
                canonical.path,
                canonical.line,
                canonical.evidence,
                canonical.confidence,
                len(occurrences),
            )
        )
    projections: tuple[tuple[str, list[tuple[object, ...]]], ...] = (
        (
            "files",
            [
                (path, digest, language, int(is_test), int(generated))
                for path, digest, language, is_test, generated in sorted(file_rows)
            ],
        ),
        (
            "nodes",
            [
                (
                    node_keys[node.id],
                    node.id,
                    node.kind,
                    node.name,
                    node.qualname,
                    node.path,
                    node.line,
                    node.end_line or node.line,
                    int(node.is_test),
                    node.language,
                    int(node.generated),
                    json.dumps(node.details, sort_keys=True),
                )
                for node in nodes
            ],
        ),
        ("relations", relation_rows),
        ("errors", sorted(set(facts.errors))),
        ("resolution_coverage", sorted(set(facts.resolution_coverage))),
    )
    digest = hashlib.sha256()
    inventory_counts: dict[str, int] = {}
    for name, rows in projections:
        digest.update(name.encode())
        digest.update(b"\0")
        for row in rows:
            digest.update(json.dumps(tuple(row), separators=(",", ":")).encode())
            digest.update(b"\0")
        inventory_counts[name] = len(rows)

    with sqlite3.connect(":memory:") as expected_search:
        expected_search.execute(
            "CREATE VIRTUAL TABLE node_search USING fts5("
            "search_text, content = '', detail = 'none', columnsize = 0, "
            "tokenize = 'unicode61 separators ''._-/''')"
        )
        expected_search.executemany(
            "INSERT INTO node_search(rowid, search_text) VALUES (?, ?)",
            (
                (
                    node_keys[node.id],
                    " ".join((node.name, node.qualname, facts.search_content.get(node.id, ""))),
                )
                for node in nodes
                if node.kind in {"class", "function", "rpc", "test"}
            ),
        )
        expected_search.execute(
            "CREATE VIRTUAL TABLE node_search_inventory USING fts5vocab(node_search, instance)"
        )
        search_rows = list(
            expected_search.execute(
                "SELECT term, doc, col, offset FROM node_search_inventory ORDER BY term, doc"
            )
        )
    digest.update(b"node_search\0")
    for row in search_rows:
        digest.update(json.dumps(tuple(row), separators=(",", ":")).encode())
        digest.update(b"\0")
    inventory_counts["search_entries"] = len(search_rows)
    return {"counts": inventory_counts, "digest": digest.hexdigest()}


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
                and metadata(connection, "schema_version") == SCHEMA_VERSION
                and metadata(connection, "index_version") == version
                and metadata(connection, "root") == str(root)
            ):
                return {
                    "status": "unchanged",
                    "corpus_hash": stored_digest,
                    "semantic_inventory": semantic_inventory(connection),
                    **counts(connection),
                }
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


def build(
    root: Path,
    database: Path | None = None,
    force: bool = False,
    *,
    reuse_database: Path | None = None,
) -> JsonObject:
    root = root.resolve()
    database = (database or database_path(root)).resolve()
    reuse_database = (reuse_database or database).resolve()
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
        digest = snapshot.corpus_hash
        live_inventory = discover_source_files(root)
        live_relative_paths = tuple(
            path.relative_to(root).as_posix() for path in live_inventory.paths
        )
        if (
            tuple(relative_paths) != live_relative_paths
            or corpus_hash(root, live_inventory.paths) != digest
        ):
            raise CodeMapSourceChangedError("Code Map snapshot does not match source corpus")
        if not force and (
            current := _current(database, digest, version, root, initial_git_fingerprint)
        ):
            return current

        rows: list[tuple[str, str, str, bool, bool]] = []
        source_info: dict[str, tuple[str, int]] = {}
        for path in snapshot.paths:
            relative = path.relative_to(snapshot.root).as_posix()
            language = LANGUAGES[path.suffix.lower()]
            source_digest, source_lines = _file_digest(path)
            source_info[relative] = (source_digest, source_lines)
            rows.append(
                (
                    relative,
                    source_digest,
                    language,
                    is_test_path(relative),
                    is_generated_path(relative),
                )
            )
        local_version = extraction_version()
        candidates = {
            path: (source_digest, language, source_info[path][1], is_test, generated)
            for path, source_digest, language, is_test, generated in rows
        }
        cached = load_cache(
            reuse_database,
            root=root,
            candidates=candidates,
            extraction_version=local_version,
        )
        extraction = extract(snapshot.root, list(snapshot.paths), source_info, cached)
        facts = extraction.facts
        with tempfile.NamedTemporaryFile(
            dir=database.parent,
            prefix=f".{database.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
        connection = sqlite3.connect(temporary)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            expected_semantic_inventory = _expected_semantic_inventory(rows, facts)
            connection.executemany("INSERT INTO files VALUES (?, ?, ?, ?, ?)", rows)
            connection.executemany(
                "INSERT INTO file_extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                cache_rows(extraction.files, local_version),
            )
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
                    ("cache_schema_version", CACHE_SCHEMA_VERSION),
                    ("root", str(root)),
                    ("worktree_fingerprint", initial_git_fingerprint or ""),
                    ("excluded_files", str(inventory.excluded_files)),
                    ("pruned_directories", str(inventory.pruned_directories)),
                    ("quality", json.dumps(quality, sort_keys=True, separators=(",", ":"))),
                ),
            )
            final_git_fingerprint = worktree_fingerprint(root)
            final_inventory = discover_source_files(root)
            final_relative_paths = tuple(
                path.relative_to(root).as_posix() for path in final_inventory.paths
            )
            if (
                final_git_fingerprint != initial_git_fingerprint
                or tuple(relative_paths) != final_relative_paths
                or corpus_hash(root, final_inventory.paths) != digest
            ):
                raise CodeMapSourceChangedError("Code Map source changed during rebuild")
            connection.commit()
        except BaseException:
            connection.close()
            temporary.unlink(missing_ok=True)
            raise
        connection.close()
        temporary.replace(database)
    with sqlite3.connect(database) as complete:
        return {
            "status": "rebuilt",
            "corpus_hash": digest,
            "expected_semantic_inventory": expected_semantic_inventory,
            "semantic_inventory": semantic_inventory(complete),
            **counts(complete),
        }

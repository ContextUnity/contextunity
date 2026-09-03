"""Disposable Code Map build orchestration."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from contextunity.forge.workspace.source_snapshot import source_snapshot

from ..code_map_currentness import MAX_CODE_MAP_FILE_BYTES, current
from . import index_inventory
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
    worktree_fingerprint,
)
from .index_quality import quality_snapshot
from .index_schema import SCHEMA, SCHEMA_VERSION
from .index_types import JsonObject
from .snapshot_cache import private_snapshot_cache

DEFAULT_DATABASE = Path("docs/generated/code-map.sqlite")


class CodeMapSourceChangedError(RuntimeError):
    """The source inventory changed while a disposable generation was built."""


def database_path(root: Path) -> Path:
    return root / DEFAULT_DATABASE


def insert_facts(connection: sqlite3.Connection, facts: Facts) -> None:
    """Persist canonical nodes, semantic relations, and searchable node text."""
    nodes = sorted(facts.nodes.values(), key=lambda item: item.id)
    connection.executemany(
        "INSERT INTO nodes(id, kind, name, qualname, path, line, end_line, "
        "is_test, language, generated, details) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (
                node.id,
                node.kind,
                node.name,
                node.qualname,
                node.path,
                node.line,
                node.end_line or node.line,
                node.is_test,
                node.language,
                node.generated,
                json.dumps(node.details, sort_keys=True),
            )
            for node in nodes
        ),
    )
    node_keys = {
        str(public_id): int(node_id)
        for node_id, public_id in connection.execute("SELECT node_id, id FROM nodes")
    }
    logical_edges: dict[tuple[str, str, str], list[Edge]] = {}
    for edge in facts.edges:
        if edge.kind != "owns" and edge.src in node_keys and edge.dst in node_keys:
            logical_edges.setdefault((edge.src, edge.dst, edge.kind), []).append(edge)
    connection.executemany(
        "INSERT INTO edges(src_node_id, dst_node_id, kind, path, line, evidence, "
        "confidence, occurrence_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (
                node_keys[src],
                node_keys[dst],
                kind,
                canonical.path,
                canonical.line,
                canonical.evidence,
                canonical.confidence,
                len(occurrences),
            )
            for (src, dst, kind), occurrences in sorted(logical_edges.items())
            for canonical in [
                min(
                    occurrences,
                    key=lambda item: (item.path, item.line, item.evidence, item.confidence),
                )
            ]
        ),
    )
    connection.executemany("INSERT INTO errors VALUES (?, ?, ?)", facts.errors)
    connection.executemany(
        "INSERT OR IGNORE INTO resolution_coverage VALUES (?, ?, ?, ?, ?)",
        sorted(facts.resolution_coverage),
    )
    connection.executemany(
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


def _expected_semantic_inventory(
    file_rows: list[tuple[str, str, str, bool, bool, int, int, int]],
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
                (path, digest, language, int(is_test), int(generated), mtime_ns, ctime_ns, size)
                for (
                    path,
                    digest,
                    language,
                    is_test,
                    generated,
                    mtime_ns,
                    ctime_ns,
                    size,
                ) in sorted(file_rows)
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
        digest.update(name.encode() + b"\0")
        for row in rows:
            digest.update(json.dumps(tuple(row), separators=(",", ":")).encode() + b"\0")
        inventory_counts[name] = len(rows)
    with closing(sqlite3.connect(":memory:")) as expected_search, expected_search:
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
        search_sql = "SELECT term, doc, col, offset FROM node_search_inventory ORDER BY term, doc"
        search_rows = list(expected_search.execute(search_sql))
    digest.update(b"node_search\0")
    for row in search_rows:
        digest.update(json.dumps(tuple(row), separators=(",", ":")).encode() + b"\0")
    inventory_counts["search_entries"] = len(search_rows)
    return {"counts": inventory_counts, "digest": digest.hexdigest()}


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
    database.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    snapshot_cache = private_snapshot_cache(database.parent)
    initial_git_fingerprint = worktree_fingerprint(root)
    inventory = discover_source_files(root)
    relative_paths = [path.relative_to(root).as_posix() for path in inventory.paths]
    version = index_inventory.INDEX_VERSION
    with source_snapshot(
        root,
        relative_paths,
        cache_dir=snapshot_cache,
        max_files=MAX_SOURCE_FILES,
        max_file_bytes=MAX_CODE_MAP_FILE_BYTES,
        max_total_bytes=MAX_SOURCE_BYTES,
    ) as snapshot:
        digest = snapshot.corpus_hash
        live_inventory = discover_source_files(root)
        live_paths = tuple(path.relative_to(root).as_posix() for path in live_inventory.paths)
        if tuple(relative_paths) != live_paths or (
            corpus_hash(root, live_inventory.paths) != digest
        ):
            raise CodeMapSourceChangedError("Code Map snapshot does not match source corpus")
        if not force and (
            current_result := current(database, digest, version, root, initial_git_fingerprint)
        ):
            return current_result
        rows: list[tuple[str, str, str, bool, bool, int, int, int]] = []
        source_info: dict[str, tuple[str, int]] = {}
        for path in snapshot.paths:
            relative = path.relative_to(snapshot.root).as_posix()
            language = LANGUAGES[path.suffix.lower()]
            captured = snapshot.source_info[relative]
            source_digest, source_lines = captured.digest, captured.lines
            descriptor_metadata = snapshot.file_metadata[relative]
            source_info[relative] = (source_digest, source_lines)
            rows.append(
                (
                    relative,
                    source_digest,
                    language,
                    is_test_path(relative),
                    is_generated_path(relative),
                    descriptor_metadata.mtime_ns,
                    descriptor_metadata.ctime_ns,
                    descriptor_metadata.size,
                )
            )
        local_version = extraction_version()
        candidates = {
            path: (source_digest, language, source_info[path][1], is_test, generated)
            for (
                path,
                source_digest,
                language,
                is_test,
                generated,
                _mtime_ns,
                _ctime_ns,
                _size,
            ) in rows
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
            connection.executemany("INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
            connection.executemany(
                "INSERT INTO file_extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                cache_rows(extraction.files, local_version),
            )
            insert_facts(connection, facts)
            connection.execute("INSERT INTO node_search(node_search) VALUES('optimize')")
            connection.commit()
            semantic_commitment = index_inventory.persisted_semantic_inventory(connection)
            file_extraction_commitment = index_inventory.file_extraction_inventory(
                connection,
                extraction_version=local_version,
            )
            search_commitment = index_inventory.search_projection_inventory(connection)
            publication = index_inventory.publication_commitment(
                digest,
                initial_git_fingerprint or "",
                semantic_commitment,
                file_extraction_commitment,
                search_commitment,
            )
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
                    ("extraction_version", local_version),
                    ("root", str(root)),
                    ("worktree_fingerprint", initial_git_fingerprint or ""),
                    ("excluded_files", str(inventory.excluded_files)),
                    ("pruned_directories", str(inventory.pruned_directories)),
                    ("quality", json.dumps(quality, sort_keys=True, separators=(",", ":"))),
                    (
                        index_inventory.SEMANTIC_INVENTORY_DIGEST_METADATA_KEY,
                        str(semantic_commitment["digest"]),
                    ),
                    (
                        index_inventory.SEMANTIC_INVENTORY_COUNTS_METADATA_KEY,
                        json.dumps(
                            semantic_commitment["counts"], sort_keys=True, separators=(",", ":")
                        ),
                    ),
                    (
                        index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY,
                        str(file_extraction_commitment["digest"]),
                    ),
                    (
                        index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY,
                        json.dumps(
                            file_extraction_commitment["counts"],
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                    ),
                    (index_inventory.PUBLICATION_COMMITMENT_METADATA_KEY, publication),
                    (
                        index_inventory.SEARCH_PROJECTION_DIGEST_METADATA_KEY,
                        str(search_commitment["digest"]),
                    ),
                    (
                        index_inventory.SEARCH_PROJECTION_COUNT_METADATA_KEY,
                        str(search_commitment["count"]),
                    ),
                ),
            )
            final_git_fingerprint = worktree_fingerprint(root)
            final_inventory = discover_source_files(root)
            final_paths = tuple(path.relative_to(root).as_posix() for path in final_inventory.paths)
            source_changed = final_git_fingerprint != initial_git_fingerprint
            source_changed |= tuple(relative_paths) != final_paths
            source_changed |= corpus_hash(root, final_inventory.paths) != digest
            if source_changed:
                raise CodeMapSourceChangedError("Code Map source changed during rebuild")
            connection.commit()
        except BaseException:
            connection.close()
            temporary.unlink(missing_ok=True)
            raise
        connection.close()
        temporary.replace(database)
    with closing(sqlite3.connect(database)) as complete, complete:
        return {
            "status": "rebuilt",
            "corpus_hash": digest,
            "expected_semantic_inventory": expected_semantic_inventory,
            "persisted_semantic_inventory": semantic_commitment,
            "file_extraction_inventory": file_extraction_commitment,
            "extraction_version": local_version,
            "search_projection_inventory": search_commitment,
            "publication_commitment": publication,
            "semantic_inventory": index_inventory.semantic_inventory(complete),
            **index_inventory.counts(complete),
        }

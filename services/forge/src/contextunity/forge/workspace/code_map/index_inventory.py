"""Canonical Code Map schema and persisted inventory commitments."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from functools import cache

from contextunity.core.types import is_json_dict

from .index_schema import SCHEMA
from .index_types import JsonObject

INDEX_VERSION = "8f9c2674b30d"
SEMANTIC_INVENTORY_DIGEST_METADATA_KEY = "semantic_inventory_digest"
SEMANTIC_INVENTORY_COUNTS_METADATA_KEY = "semantic_inventory_counts"
FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY = "file_extraction_inventory_digest"
FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY = "file_extraction_inventory_counts"
PUBLICATION_COMMITMENT_METADATA_KEY = "publication_commitment"
SEARCH_PROJECTION_DIGEST_METADATA_KEY = "search_projection_digest"
SEARCH_PROJECTION_COUNT_METADATA_KEY = "search_projection_count"


_SCHEMA_ENTRY_QUERY = "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
_PAYLOAD_BLOB_CHUNK_BYTES = 64 * 1024


def _normalize_schema_sql(value: str) -> str:
    return " ".join(value.split()).casefold()


def _schema_inventory(
    connection: sqlite3.Connection,
) -> tuple[tuple[str, str, str, str | None], ...]:
    inventory: list[tuple[str, str, str, str | None]] = []
    for row in connection.execute(_SCHEMA_ENTRY_QUERY):
        if (
            len(row) != 4
            or not all(isinstance(value, str) for value in row[:3])
            or (row[3] is not None and not isinstance(row[3], str))
        ):
            raise ValueError("Code Map schema inventory is malformed")
        kind, name, table, sql = row
        if kind not in {"index", "table", "trigger", "view"}:
            raise ValueError("Code Map schema contains an unsupported object")
        inventory.append((kind, name, table, _normalize_schema_sql(sql) if sql else None))
    return tuple(inventory)


@cache
def _canonical_schema_inventory() -> tuple[tuple[str, str, str, str | None], ...]:
    with closing(sqlite3.connect(":memory:")) as connection, connection:
        connection.executescript(SCHEMA)
        inventory = _schema_inventory(connection)
    if not any(name == "node_search_data" for _kind, name, _table, _sql in inventory):
        raise RuntimeError("Canonical Code Map schema lacks FTS shadow objects")
    return inventory


def validate_canonical_schema(connection: sqlite3.Connection) -> None:
    """Reject any durable SQLite object outside the exact canonical inventory."""
    if _schema_inventory(connection) != _canonical_schema_inventory():
        raise ValueError("Code Map schema inventory is not canonical")


def canonical_schema_valid(connection: sqlite3.Connection) -> bool:
    """Return whether one database has the exact canonical SQLite inventory."""
    try:
        validate_canonical_schema(connection)
    except (sqlite3.Error, ValueError):
        return False
    return True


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
        "excluded_files": int(_metadata(connection, "excluded_files") or 0),
        "pruned_directories": int(_metadata(connection, "pruned_directories") or 0),
        "languages": languages,
    }


def _metadata(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def _semantic_inventory(connection: sqlite3.Connection, *, include_search: bool) -> JsonObject:
    """Return an exact digest of durable semantic projections, optionally including FTS terms."""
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

    if not include_search:
        return {"counts": inventory_counts, "digest": digest.hexdigest()}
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


def persisted_semantic_inventory(connection: sqlite3.Connection) -> JsonObject:
    """Return the complete read-only-safe durable semantic inventory commitment."""
    return _semantic_inventory(connection, include_search=False)


def semantic_inventory(connection: sqlite3.Connection) -> JsonObject:
    """Return an exact bounded digest of every searchable relationship projection."""
    return _semantic_inventory(connection, include_search=True)


def search_projection_inventory(connection: sqlite3.Connection) -> JsonObject:
    """Return a read-only commitment over the persisted FTS search projection."""
    digest = hashlib.sha256()
    count = 0
    for name, statement in (
        ("data", "SELECT * FROM node_search_data ORDER BY id"),
        ("idx", "SELECT * FROM node_search_idx ORDER BY segid, term, pgno"),
        ("config", "SELECT * FROM node_search_config ORDER BY k"),
    ):
        digest.update(name.encode())
        digest.update(b"\0")
        for row in connection.execute(statement):
            count += 1
            for value in row:
                encoded = value if isinstance(value, bytes) else json.dumps(value).encode()
                digest.update(b"B" if isinstance(value, bytes) else b"J")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
    return {"count": count, "digest": digest.hexdigest()}


def search_projection_metadata_valid(values: dict[str, str], inventory: JsonObject) -> bool:
    """Check the canonical metadata encoding for the durable FTS projection."""
    digest = values.get(SEARCH_PROJECTION_DIGEST_METADATA_KEY)
    count = inventory.get("count")
    return (
        isinstance(digest, str)
        and len(digest) == 64
        and not any(character not in "0123456789abcdef" for character in digest)
        and isinstance(count, int)
        and count >= 0
        and digest == inventory.get("digest")
        and values.get(SEARCH_PROJECTION_COUNT_METADATA_KEY) == str(count)
    )


def _payload_blob_matches_metadata(
    connection: sqlite3.Connection,
    row: tuple[object, ...],
    *,
    check: Callable[[], None] | None,
    extraction_version: str | None,
) -> bool:
    if len(row) != 17:
        return False
    (
        rowid,
        path,
        source_digest,
        language,
        row_extraction_version,
        schema_version,
        tool_version,
        payload_format,
        payload_version,
        payload_digest,
        payload_bytes,
        canonical_digest,
        canonical_bytes,
        file_digest,
        file_language,
        file_is_test,
        file_generated,
    ) = row
    if (
        type(rowid) is not int
        or not isinstance(path, str)
        or not isinstance(source_digest, str)
        or not isinstance(language, str)
        or not isinstance(row_extraction_version, str)
        or not isinstance(schema_version, str)
        or not isinstance(tool_version, str)
        or not isinstance(payload_format, str)
        or not isinstance(payload_version, str)
        or not isinstance(payload_digest, str)
        or not isinstance(canonical_digest, str)
        or not isinstance(file_digest, str)
        or not isinstance(file_language, str)
        or type(payload_bytes) is not int
        or type(canonical_bytes) is not int
        or type(file_is_test) is not int
        or type(file_generated) is not int
        or payload_bytes < 0
        or canonical_bytes < 0
        or file_is_test not in {0, 1}
        or file_generated not in {0, 1}
        or source_digest != file_digest
        or language != file_language
    ):
        return False
    try:
        # Decode the payload from the row's exact file identity and classifier.
        # Commitment hashes alone cannot prove that a correlated payload is valid.
        from .index_cache import (
            CACHE_SCHEMA_VERSION,
            MAX_PAYLOAD_BYTES,
            PAYLOAD_FORMAT,
            PAYLOAD_VERSION,
            TOOL_VERSION,
            CacheCodecError,
            decode,
        )

        if (
            (extraction_version is not None and row_extraction_version != extraction_version)
            or schema_version != CACHE_SCHEMA_VERSION
            or tool_version != TOOL_VERSION
            or payload_format != PAYLOAD_FORMAT
            or payload_version != PAYLOAD_VERSION
            or payload_bytes > MAX_PAYLOAD_BYTES
        ):
            return False
    except (ImportError, ValueError):
        return False
    try:
        with connection.blobopen("file_extractions", "payload", rowid, readonly=True) as payload:
            actual_bytes = len(payload)
            digest = hashlib.sha256()
            contents = bytearray()
            remaining = actual_bytes
            while remaining:
                if check is not None:
                    check()
                chunk = payload.read(min(_PAYLOAD_BLOB_CHUNK_BYTES, remaining))
                if not chunk:
                    return False
                digest.update(chunk)
                contents.extend(chunk)
                remaining -= len(chunk)
    except (sqlite3.Error, ValueError):
        return False
    actual_digest = digest.hexdigest()
    if not (
        actual_bytes == payload_bytes == canonical_bytes
        and actual_digest == payload_digest == canonical_digest
    ):
        return False
    try:
        decode(
            bytes(contents),
            path,
            source_digest,
            language,
            is_test=bool(file_is_test),
            generated=bool(file_generated),
        )
    except (CacheCodecError, RecursionError, TypeError, ValueError, UnicodeError):
        return False
    return True


def file_extraction_inventory(
    connection: sqlite3.Connection,
    *,
    extraction_version: str | None = None,
    check: Callable[[], None] | None = None,
) -> JsonObject:
    """Return the complete ordered persisted source/extraction inventory commitment."""
    digest = hashlib.sha256()
    counts: dict[str, int] = {}
    projections = (
        ("files", "SELECT path, digest, language, is_test, generated FROM files ORDER BY path"),
        (
            "file_extractions",
            "SELECT file_extractions.rowid, file_extractions.path, "
            "file_extractions.source_digest, file_extractions.language, "
            "file_extractions.extraction_version, file_extractions.schema_version, "
            "file_extractions.tool_version, file_extractions.payload_format, "
            "file_extractions.payload_version, file_extractions.payload_digest, "
            "file_extractions.payload_bytes, file_extractions.canonical_digest, "
            "file_extractions.canonical_bytes, files.digest, files.language, files.is_test, "
            "files.generated FROM file_extractions "
            "LEFT JOIN files ON files.path = file_extractions.path "
            "ORDER BY file_extractions.path",
        ),
    )
    for name, statement in projections:
        count = 0
        digest.update(name.encode())
        digest.update(b"\0")
        for row in connection.execute(statement):
            if check is not None:
                check()
            if name == "file_extractions":
                if not _payload_blob_matches_metadata(
                    connection,
                    tuple(row),
                    check=check,
                    extraction_version=extraction_version,
                ):
                    raise ValueError("File extraction payload does not match persisted metadata")
                row = row[1:13]
            count += 1
            digest.update(json.dumps(tuple(row), separators=(",", ":")).encode())
            digest.update(b"\0")
        counts[name] = count
    return {"counts": counts, "digest": digest.hexdigest()}


def _inventory_metadata(
    values: dict[str, str], *, digest_key: str, counts_key: str
) -> JsonObject | None:
    """Decode one canonical publication commitment without repairing legacy metadata."""
    digest = values.get(digest_key)
    encoded_counts = values.get(counts_key)
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest)
        or not isinstance(encoded_counts, str)
    ):
        return None
    try:
        raw_counts = json.loads(encoded_counts)
    except json.JSONDecodeError:
        return None
    if not is_json_dict(raw_counts):
        return None
    counts: dict[str, int] = {}
    for key, value in raw_counts.items():
        if type(value) is not int or value < 0:
            return None
        counts[key] = value
    if json.dumps(counts, sort_keys=True, separators=(",", ":")) != encoded_counts:
        return None
    return {"digest": digest, "counts": counts}


def publication_commitment(
    corpus_hash: str,
    worktree_fingerprint: str,
    semantic_inventory: JsonObject,
    file_extraction_inventory: JsonObject,
    search_projection_inventory: JsonObject,
) -> str:
    """Bind snapshot identity to the immutable persisted projection commitments."""
    digest = hashlib.sha256(b"contextunity-code-map-publication-v1\0")
    for value in (
        corpus_hash,
        worktree_fingerprint,
        json.dumps(semantic_inventory, sort_keys=True, separators=(",", ":")),
        json.dumps(file_extraction_inventory, sort_keys=True, separators=(",", ":")),
        json.dumps(search_projection_inventory, sort_keys=True, separators=(",", ":")),
    ):
        digest.update(value.encode())
        digest.update(b"\0")
    return digest.hexdigest()


def publication_commitment_valid(
    values: dict[str, str],
    semantic_inventory: JsonObject,
    file_extraction_inventory: JsonObject,
    search_projection_inventory: JsonObject,
) -> bool:
    """Reject identity metadata that is not committed to the durable graph projections."""
    corpus_hash = values.get("corpus_hash")
    worktree_fingerprint = values.get("worktree_fingerprint")
    commitment = values.get(PUBLICATION_COMMITMENT_METADATA_KEY)
    if (
        not isinstance(corpus_hash, str)
        or len(corpus_hash) != 64
        or any(character not in "0123456789abcdef" for character in corpus_hash)
        or not isinstance(worktree_fingerprint, str)
        or (
            worktree_fingerprint
            and (
                len(worktree_fingerprint) != 64
                or any(character not in "0123456789abcdef" for character in worktree_fingerprint)
            )
        )
        or not isinstance(commitment, str)
        or len(commitment) != 64
        or any(character not in "0123456789abcdef" for character in commitment)
    ):
        return False
    return commitment == publication_commitment(
        corpus_hash,
        worktree_fingerprint,
        semantic_inventory,
        file_extraction_inventory,
        search_projection_inventory,
    )


def persisted_inventory_metadata_valid(
    connection: sqlite3.Connection, *, check: Callable[[], None] | None = None
) -> bool:
    """Verify immutable publication commitments against the current persisted projections."""
    try:
        values: dict[str, str] = {}
        for row in connection.execute("SELECT key, value FROM metadata"):
            if len(row) != 2 or not isinstance(row[0], str) or not isinstance(row[1], str):
                return False
            values[row[0]] = row[1]
        expected_semantic = _inventory_metadata(
            values,
            digest_key=SEMANTIC_INVENTORY_DIGEST_METADATA_KEY,
            counts_key=SEMANTIC_INVENTORY_COUNTS_METADATA_KEY,
        )
        expected_file_extractions = _inventory_metadata(
            values,
            digest_key=FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY,
            counts_key=FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY,
        )
        extraction_version = values.get("extraction_version")
        if (
            not isinstance(extraction_version, str)
            or len(extraction_version) != 12
            or any(character not in "0123456789abcdef" for character in extraction_version)
        ):
            return False
        actual_semantic_inventory = persisted_semantic_inventory(connection)
        actual_file_extraction_inventory = file_extraction_inventory(
            connection,
            extraction_version=extraction_version,
            check=check,
        )
        actual_search_projection_inventory = search_projection_inventory(connection)
        return (
            expected_semantic is not None
            and expected_file_extractions is not None
            and actual_semantic_inventory == expected_semantic
            and actual_file_extraction_inventory == expected_file_extractions
            and search_projection_metadata_valid(values, actual_search_projection_inventory)
            and publication_commitment_valid(
                values,
                actual_semantic_inventory,
                actual_file_extraction_inventory,
                actual_search_projection_inventory,
            )
        )
    except (sqlite3.Error, TypeError, ValueError):
        return False

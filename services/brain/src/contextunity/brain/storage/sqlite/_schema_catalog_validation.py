"""Exact SQLite v1 catalog validation with sqlite-vec ownership checks."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from functools import lru_cache

from ._schema_core_catalog import core_catalog_statements
from ._schema_ddl import build_core_ddl
from ._schema_engrams import engram_catalog_statements
from ._schema_graph_enrichment import (
    pre_consolidation_graph_enrichment_statements,
)
from ._schema_runtime_catalog import runtime_catalog_statements
from ._schema_vector import build_vector_ddl

_VEC_SHADOW_CATALOG = (
    (
        "vec_cells_chunks",
        'CREATE TABLE "vec_cells_chunks"('
        "chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,size INTEGER NOT NULL,"
        "validity BLOB NOT NULL,rowids BLOB NOT NULL)",
    ),
    ("vec_cells_info", 'CREATE TABLE "vec_cells_info" (key text primary key, value any)'),
    (
        "vec_cells_rowids",
        'CREATE TABLE "vec_cells_rowids"('
        "rowid INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,"
        "chunk_id INTEGER,chunk_offset INTEGER)",
    ),
    (
        "vec_cells_vector_chunks00",
        'CREATE TABLE "vec_cells_vector_chunks00"(rowid PRIMARY KEY,vectors BLOB NOT NULL)',
    ),
)
_SOURCE_VEC_CELLS_PREFIX = "CREATE VIRTUAL TABLE IF NOT EXISTS vec_cells USING vec0("
_PERSISTED_VEC_CELLS_PREFIX = "CREATE VIRTUAL TABLE vec_cells USING vec0("
_PRE_TRACE_CATALOG_SHA256 = "baa70d04bf01f1e25fc6c8ee8688aa2b49cedd34202c83bdaabac54d21b4deab"
_PRE_TRACE_NO_RETIREMENT_CATALOG_SHA256 = (
    "a1b85cd3425243255e9334b7c6570f84e92b0b4a23d5928f7b16156495789907"
)
_PRE_RETIREMENT_CATALOG_SHA256 = "94888ef6fb407c226e9da8bdbfc0fbe5f9aad0b5b5f037ae9a3bcadc91460221"
_PRE_TRACE_SOURCE_UPGRADED_CATALOG_SHA256 = (
    "d459e3bccafd7d67f8192899c3a3336a37e359671d905f5bba7501682761d36e"
)
_PRE_TRACE_NO_RETIREMENT_SOURCE_UPGRADED_CATALOG_SHA256 = (
    "f376f7da4e2a4ef901d172c7d7c173c77edaf7621e7ad4d319f83c92ba03241e"
)
_PRE_RETIREMENT_SOURCE_UPGRADED_CATALOG_SHA256 = (
    "3462c162aa3781d0eb5f3bd6c98c90a54f6f2ba0df11b370115c70834c795550"
)
_PRE_P202_CURRENT_CATALOG_SHA256 = (
    "26304eb390fb49dc355ab07747d804849815da12383259ecd7d37b9905ec7d79"
)


def sqlite_v1_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None = None,
) -> bool:
    """Return whether durable objects are canonical, including sqlite-vec shadows."""
    return _durable_catalog(db) == _canonical_sqlite_catalog() and _vector_catalog_is_canonical(
        db,
        vector_dim=vector_dim,
    )


def sqlite_v1_pre_consolidation_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None = None,
) -> bool:
    """Return whether a database is the exact released v1 catalog before CU-384."""
    return _durable_catalog(
        db
    ) == _pre_consolidation_sqlite_catalog() and _vector_catalog_is_canonical(
        db, vector_dim=vector_dim
    )


def sqlite_v1_pre_p202_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None = None,
) -> bool:
    """Return whether a database has the exact v1 catalog before the source-kind cutover."""
    return _catalog_sha256(db) == _PRE_P202_CURRENT_CATALOG_SHA256 and _vector_catalog_is_canonical(
        db, vector_dim=vector_dim
    )


def sqlite_v1_pre_trace_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None = None,
) -> bool:
    """Return whether a database is the exact predecessor before trace v1."""
    return _catalog_sha256(db) in {
        _PRE_TRACE_CATALOG_SHA256,
        _PRE_TRACE_SOURCE_UPGRADED_CATALOG_SHA256,
        _PRE_TRACE_NO_RETIREMENT_SOURCE_UPGRADED_CATALOG_SHA256,
    } and _vector_catalog_is_canonical(db, vector_dim=vector_dim)


def sqlite_v1_pre_retirement_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None = None,
) -> bool:
    """Return whether a database is the exact released catalog before CU-384 retirement."""
    return _catalog_sha256(db) in {
        _PRE_RETIREMENT_CATALOG_SHA256,
        _PRE_RETIREMENT_SOURCE_UPGRADED_CATALOG_SHA256,
    } and _vector_catalog_is_canonical(db, vector_dim=vector_dim)


def sqlite_v1_pre_trace_without_retirement_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None = None,
) -> bool:
    """Return whether the exact source-upgrade predecessor has historic traces and no CU-384 tables."""
    return _catalog_sha256(db) in {
        _PRE_TRACE_NO_RETIREMENT_CATALOG_SHA256,
        _PRE_TRACE_NO_RETIREMENT_SOURCE_UPGRADED_CATALOG_SHA256,
    } and _vector_catalog_is_canonical(db, vector_dim=vector_dim)


def _catalog_sha256(db: sqlite3.Connection) -> str:
    catalog = json.dumps(_durable_catalog(db), separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(catalog.encode()).hexdigest()


def _durable_catalog(db: sqlite3.Connection) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (str(kind), str(name), _normalize_sql(str(definition)))
        for kind, name, definition in db.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE type IN ('table', 'index', 'trigger', 'view') AND sql IS NOT NULL "
            "AND name NOT IN ('sqlite_sequence', 'vec_cells', "
            "'vec_cells_chunks', 'vec_cells_info', 'vec_cells_rowids', "
            "'vec_cells_vector_chunks00') ORDER BY type, name"
        ).fetchall()
    )


@lru_cache(maxsize=1)
def _canonical_sqlite_catalog() -> tuple[tuple[str, str, str], ...]:
    reference = sqlite3.connect(":memory:")
    try:
        reference.execute("PRAGMA foreign_keys = ON")
        for statement in build_core_ddl():
            reference.execute(statement)
        return _durable_catalog(reference)
    finally:
        reference.close()


@lru_cache(maxsize=1)
def _pre_consolidation_sqlite_catalog() -> tuple[tuple[str, str, str], ...]:
    reference = sqlite3.connect(":memory:")
    try:
        reference.execute("PRAGMA foreign_keys = ON")
        for statement in (
            core_catalog_statements()
            + pre_consolidation_graph_enrichment_statements()
            + runtime_catalog_statements()
            + engram_catalog_statements()
        ):
            reference.execute(statement)
        return _durable_catalog(reference)
    finally:
        reference.close()


def _vector_catalog_is_canonical(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None,
) -> bool:
    try:
        objects = tuple(
            (str(kind), str(name), _normalize_sql(str(definition)))
            for kind, name, definition in db.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE sql IS NOT NULL AND (name = 'vec_cells' OR name LIKE 'vec_cells_%') "
                "ORDER BY name"
            ).fetchall()
        )
    except sqlite3.DatabaseError:
        return False
    if not objects:
        return True
    virtual = next((definition for _, name, definition in objects if name == "vec_cells"), None)
    shadows = tuple((name, definition) for _, name, definition in objects if name != "vec_cells")
    if virtual is None or shadows != _normalized_vec_shadow_catalog():
        return False
    return _matches_vec_cells_definition(virtual, vector_dim=vector_dim)


@lru_cache(maxsize=1)
def _normalized_vec_shadow_catalog() -> tuple[tuple[str, str], ...]:
    return tuple((name, _normalize_sql(definition)) for name, definition in _VEC_SHADOW_CATALOG)


@lru_cache(maxsize=1)
def _vec_cells_definition_pattern(vector_dim: int | None) -> re.Pattern[str]:
    dimension = 1 if vector_dim is None else vector_dim
    template = _normalize_persisted_vec_cells_definition(build_vector_ddl(dimension)[0])
    expression = re.escape(template)
    if vector_dim is None:
        expression = expression.replace(r"float\[1\]", r"float\[\d+\]")
    return re.compile(expression)


def _matches_vec_cells_definition(definition: str, *, vector_dim: int | None) -> bool:
    return (
        _vec_cells_definition_pattern(vector_dim).fullmatch(
            _normalize_persisted_vec_cells_definition(definition)
        )
        is not None
    )


def _normalize_persisted_vec_cells_definition(definition: str) -> str:
    """Restore SQLite's one known sqlite-vec virtual-table prefix rewrite."""
    normalized = _normalize_sql(definition)
    prefix = normalized[: len(_SOURCE_VEC_CELLS_PREFIX)]
    if prefix != _SOURCE_VEC_CELLS_PREFIX:
        return normalized
    return _PERSISTED_VEC_CELLS_PREFIX + normalized[len(_SOURCE_VEC_CELLS_PREFIX) :]


def _normalize_sql(definition: str) -> str:
    """Collapse non-semantic SQL whitespace without changing quoted values."""
    normalized: list[str] = []
    quote: str | None = None
    whitespace_pending = False
    index = 0
    while index < len(definition):
        character = definition[index]
        if quote is not None:
            normalized.append(character)
            if character == quote:
                if index + 1 < len(definition) and definition[index + 1] == quote:
                    normalized.append(quote)
                    index += 1
                else:
                    quote = None
        elif character in ("'", '"'):
            if whitespace_pending:
                normalized.append(" ")
                whitespace_pending = False
            normalized.append(character)
            quote = character
        elif character.isspace():
            whitespace_pending = bool(normalized)
        else:
            if whitespace_pending:
                normalized.append(" ")
                whitespace_pending = False
            normalized.append(character)
        index += 1
    return "".join(normalized)


__all__ = (
    "sqlite_v1_catalog_is_canonical",
    "sqlite_v1_pre_p202_catalog_is_canonical",
    "sqlite_v1_pre_consolidation_catalog_is_canonical",
    "sqlite_v1_pre_retirement_catalog_is_canonical",
    "sqlite_v1_pre_trace_catalog_is_canonical",
    "sqlite_v1_pre_trace_without_retirement_catalog_is_canonical",
)

"""Exact SQLite v1 catalog validation with sqlite-vec ownership checks."""

from __future__ import annotations

import re
import sqlite3
from functools import lru_cache

from ._schema_ddl import build_core_ddl
from ._schema_vector import build_vector_ddl


def sqlite_v1_catalog_is_canonical(db: sqlite3.Connection) -> bool:
    """Return whether durable objects are canonical, including sqlite-vec shadows."""
    return _durable_catalog(db) == _canonical_sqlite_catalog() and _vector_catalog_is_canonical(db)


def _durable_catalog(db: sqlite3.Connection) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (str(kind), str(name), " ".join(str(definition).split()))
        for kind, name, definition in db.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE type IN ('table', 'index', 'trigger', 'view') AND sql IS NOT NULL "
            "AND NOT (type = 'table' AND name = 'vec_cells' "
            "AND lower(sql) LIKE 'create virtual table%') ORDER BY type, name"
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


def _vector_catalog_is_canonical(db: sqlite3.Connection) -> bool:
    try:
        objects = tuple(
            (str(name), str(kind))
            for name, kind in db.execute(
                "SELECT name, type FROM pragma_table_list "
                "WHERE schema = 'main' AND type IN ('virtual', 'shadow') ORDER BY name"
            ).fetchall()
        )
    except sqlite3.DatabaseError:
        return False
    if not objects:
        return True
    virtual = tuple(name for name, kind in objects if kind == "virtual")
    shadows = tuple(name for name, kind in objects if kind == "shadow")
    if (
        virtual != ("vec_cells",)
        or not shadows
        or any(not name.startswith("vec_cells_") for name in shadows)
    ):
        return False
    definition = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
    ).fetchone()
    return definition is not None and _matches_vec_cells_definition(str(definition[0]))


@lru_cache(maxsize=1)
def _vec_cells_definition_pattern() -> re.Pattern[str]:
    template = " ".join(build_vector_ddl(1)[0].split())
    expression = re.escape(template).replace(r"float\[1\]", r"float\[\d+\]")
    return re.compile(expression, re.IGNORECASE)


def _matches_vec_cells_definition(definition: str) -> bool:
    return _vec_cells_definition_pattern().fullmatch(" ".join(definition.split())) is not None


__all__ = ("sqlite_v1_catalog_is_canonical",)

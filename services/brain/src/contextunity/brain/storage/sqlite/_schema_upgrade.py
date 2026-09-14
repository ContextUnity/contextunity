# pyright: reportPrivateUsage=false
"""Add current catalog objects to the exact prior canonical Brain schema."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from ._schema_catalog_validation import _durable_catalog, _vector_catalog_is_canonical
from ._schema_ddl import build_core_ddl

_PRE_ENGRAM_CATALOG_SHA256 = "babc8a20d46bd2e5be3dc87511c8a018417449c2a3a5ae7bce7394b8a562c7d6"
_SOURCE_TABLES = ("cell_sources", "cell_source_revisions")


def upgrade_canonical_source_catalog(db: sqlite3.Connection, *, vector_dim: int) -> None:
    """Extend an exact predecessor inside the caller's schema transaction."""
    catalog = json.dumps(_durable_catalog(db), separators=(",", ":"), ensure_ascii=True)
    if hashlib.sha256(catalog.encode()).hexdigest() != _PRE_ENGRAM_CATALOG_SHA256:
        return
    if not _vector_catalog_is_canonical(db, vector_dim=vector_dim):
        return
    if not db.in_transaction or db.execute("PRAGMA foreign_keys").fetchone()[0] != 0:
        raise sqlite3.IntegrityError("Brain catalog upgrade requires the schema transaction")
    marker = db.execute(
        "SELECT value FROM schema_meta WHERE key='brain_schema_baseline'"
    ).fetchone()
    if marker is None or marker[0] != "v1":
        raise sqlite3.IntegrityError("SQLite Brain schema requires the v1 baseline")
    integrity = db.execute("PRAGMA integrity_check(1)").fetchone()
    if (
        integrity is None
        or integrity[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise sqlite3.IntegrityError("SQLite Brain source catalog has invalid records")
    columns: dict[str, str] = {}
    for table in _SOURCE_TABLES:
        columns[table] = ",".join(str(row[1]) for row in db.execute(f"PRAGMA table_info({table})"))
        db.execute(f"CREATE TEMP TABLE saved_{table} AS SELECT * FROM {table}")
        db.execute(f"DROP TABLE {table}")
    for statement in build_core_ddl():
        db.execute(statement)
    for table in _SOURCE_TABLES:
        names = columns[table]
        db.execute(
            f"INSERT INTO {table} ({names},redaction_status) "
            f"SELECT {names},'not_redacted' FROM saved_{table}"
        )
        db.execute(f"DROP TABLE saved_{table}")


__all__ = ["upgrade_canonical_source_catalog"]

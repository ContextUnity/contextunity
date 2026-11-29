# pyright: reportPrivateUsage=false
"""Add current catalog objects to the exact prior canonical Brain schema."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from ..execution_trace_v1_migration import convert_historic_execution_trace, converted_trace_columns
from ._schema_catalog_validation import (
    _durable_catalog,
    _vector_catalog_is_canonical,
    sqlite_v1_pre_p202_catalog_is_canonical,
    sqlite_v1_pre_retirement_catalog_is_canonical,
    sqlite_v1_pre_trace_catalog_is_canonical,
    sqlite_v1_pre_trace_without_retirement_catalog_is_canonical,
)
from ._schema_ddl import build_core_ddl
from ._schema_graph_enrichment import EXECUTION_TRACES_V1_STATEMENT, graph_enrichment_statements

_PRE_ENGRAM_CATALOG_SHA256 = "babc8a20d46bd2e5be3dc87511c8a018417449c2a3a5ae7bce7394b8a562c7d6"
_SOURCE_TABLES = ("cell_sources", "cell_source_revisions")


def upgrade_canonical_source_catalog(db: sqlite3.Connection, *, vector_dim: int) -> None:
    """Extend an exact predecessor inside the caller's schema transaction."""
    catalog = json.dumps(_durable_catalog(db), separators=(",", ":"), ensure_ascii=True)
    digest = hashlib.sha256(catalog.encode()).hexdigest()
    if not (
        digest == _PRE_ENGRAM_CATALOG_SHA256
        or sqlite_v1_pre_p202_catalog_is_canonical(db, vector_dim=vector_dim)
        or sqlite_v1_pre_trace_catalog_is_canonical(db, vector_dim=vector_dim)
        or sqlite_v1_pre_trace_without_retirement_catalog_is_canonical(db, vector_dim=vector_dim)
        or sqlite_v1_pre_retirement_catalog_is_canonical(db, vector_dim=vector_dim)
    ):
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


_TRACE_COLUMNS = (
    "id, tenant_id, agent_id, session_id, user_id, graph_name, tool_calls, token_usage, "
    "timing_ms, security_flags, metadata, provenance, created_at, graph_run_id, payload_digest, "
    "terminal_status, terminal_reason, trace_schema_version, prompt_evidence, steps, "
    "control_evidence, final_verdict"
)


def upgrade_execution_trace_v1_catalog(db: sqlite3.Connection, *, vector_dim: int) -> None:
    """Replace the exact predecessor trace table inside its schema transaction."""
    if not (
        sqlite_v1_pre_trace_catalog_is_canonical(db, vector_dim=vector_dim)
        or sqlite_v1_pre_trace_without_retirement_catalog_is_canonical(db, vector_dim=vector_dim)
    ):
        return
    if not db.in_transaction or db.execute("PRAGMA foreign_keys").fetchone()[0] != 0:
        raise sqlite3.IntegrityError("execution trace upgrade requires the schema transaction")
    rows = db.execute(f"SELECT {_TRACE_COLUMNS} FROM execution_traces").fetchall()
    column_names = tuple(column.strip() for column in _TRACE_COLUMNS.split(","))
    converted = [
        (
            converted_trace_columns(
                convert_historic_execution_trace(dict(zip(column_names, row, strict=True))),
                created_at=row[12],
            )
        )
        for row in rows
    ]
    db.execute("PRAGMA legacy_alter_table=ON")
    db.execute("ALTER TABLE execution_traces RENAME TO execution_traces_historic")
    db.execute(EXECUTION_TRACES_V1_STATEMENT)
    placeholders = ",".join("?" for _ in column_names)
    db.executemany(
        f"INSERT INTO execution_traces ({_TRACE_COLUMNS}) VALUES ({placeholders})",
        converted,
    )
    db.execute("DROP TABLE execution_traces_historic")
    db.execute("PRAGMA legacy_alter_table=OFF")
    for statement in graph_enrichment_statements():
        if (
            statement.startswith(("CREATE INDEX", "CREATE UNIQUE INDEX"))
            and "execution_traces" in statement
        ):
            db.execute(statement)


def drop_retired_consolidation_catalog(
    db: sqlite3.Connection,
    *,
    recognized_legacy_catalog: bool,
) -> None:
    """Drop retired run tables only after an exact predecessor catalog was recognized."""
    if not recognized_legacy_catalog:
        return
    if not db.in_transaction or db.execute("PRAGMA foreign_keys").fetchone()[0] != 0:
        raise sqlite3.IntegrityError("Brain catalog retirement requires the schema transaction")
    marker = db.execute(
        "SELECT value FROM schema_meta WHERE key='brain_schema_baseline'"
    ).fetchone()
    if marker is None or marker[0] != "v1":
        raise sqlite3.IntegrityError("SQLite Brain schema requires the v1 baseline")
    db.execute("DROP TRIGGER IF EXISTS consolidation_evidence_snapshots_no_update")
    db.execute("DROP TRIGGER IF EXISTS consolidation_evidence_snapshots_no_delete")
    db.execute("DROP TABLE IF EXISTS consolidation_evidence_snapshots")
    db.execute("DROP TABLE IF EXISTS consolidation_runs")


__all__ = (
    "drop_retired_consolidation_catalog",
    "upgrade_canonical_source_catalog",
    "upgrade_execution_trace_v1_catalog",
)

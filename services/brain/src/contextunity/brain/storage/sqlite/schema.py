"""SQLite DDL schema management for local Brain backend."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from functools import lru_cache
from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.search_cells import CELL_KINDS
from contextunity.core.types import JsonDict, is_json_dict

logger = get_contextunit_logger(__name__)

# Current schema version — bump when adding tables/columns.
SCHEMA_VERSION = 18

# CP-1 breaking preflight rename map (legacy -> canonical), mirrors the
# Postgres preflight in `postgres/schema.py`. A developer's persistent
# `~/.contextunity/brain_local.sqlite3` predates this rename, so it must be
# converted in place — otherwise `CREATE TABLE IF NOT EXISTS cells` would
# create an empty canonical table alongside the untouched legacy one.
_TABLE_RENAMES: tuple[tuple[str, str], ...] = (
    ("blackboard_records", "blackboard"),
    ("knowledge_nodes", "cells"),
    ("knowledge_edges", "cell_edges"),
    ("agent_traces", "event_journal"),
    # sqlite-vec virtual table mirroring the `cells` rename above — without
    # this, an existing local DB's vector data stays orphaned in
    # `vec_knowledge_nodes` while `build_vector_ddl()` creates a new, empty
    # `vec_cells` and all search/insert code reads/writes only that one.
    ("vec_knowledge_nodes", "vec_cells"),
)
_COLUMN_RENAMES: tuple[tuple[str, str, str], ...] = (
    ("cells", "taxonomy_path", "scope_path"),
    ("cells", "node_kind", "cell_kind"),
)

_SOURCE_LIFECYCLE_TABLES = frozenset(
    {"cell_sources", "cell_source_revisions", "cell_source_revision_cells"}
)
_SOURCE_LIFECYCLE_INDEXES = frozenset(
    {
        "idx_cells_source_revision",
        "idx_cell_sources_lookup",
        "idx_cell_source_revisions_source",
        "idx_cell_source_revision_cells_source",
    }
)
_SOURCE_LIFECYCLE_TRIGGERS = frozenset(
    {
        "cells_source_managed_immutable_guard",
        "cell_source_revision_cells_provenance_insert_guard",
        "cell_source_revisions_no_update",
        "cell_source_revisions_no_delete",
        "cell_source_revision_cells_no_update",
        "cell_source_revision_cells_no_delete",
    }
)

# Event Journal v0 columns (storage only — no public Event Journal RPCs yet),
# added to Postgres by its preflight migration. Backfilled here the same way
# for an existing local SQLite DB that predates them; the CREATE TABLE below
# already includes them for a fresh DB.
# ``event_id`` has no UNIQUE constraint in SQLite: ``ALTER TABLE ADD COLUMN``
# does not support adding a UNIQUE constraint after table creation (a SQLite
# limitation, not an oversight), and nothing writes/reads this column yet.
_EXECUTION_TRACE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("graph_run_id", "TEXT"),
    ("payload_digest", "TEXT"),
    ("terminal_status", "TEXT"),
    ("terminal_reason", "TEXT"),
    ("trace_schema_version", "TEXT NOT NULL DEFAULT 'legacy_v0'"),
    ("prompt_evidence", "TEXT NOT NULL DEFAULT '[]'"),
    ("steps", "TEXT NOT NULL DEFAULT '[]'"),
    ("control_evidence", "TEXT NOT NULL DEFAULT '{}'"),
    ("final_verdict", "TEXT NOT NULL DEFAULT '{}'"),
)


def _rebuild_legacy_trace_table(db: sqlite3.Connection) -> None:
    """Map recognized legacy trace rows and reject generic-event semantics."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(event_journal)").fetchall()}
    generic = {"event_type", "severity", "status", "payload", "source_refs"}
    if generic.issubset(columns):
        unknown = db.execute(
            """
            SELECT 1 FROM event_journal
            WHERE event_type <> 'trace.logged'
               OR severity <> 'info'
               OR status <> 'recorded'
               OR payload NOT IN ('{}', '')
               OR source_refs NOT IN ('[]', '')
            LIMIT 1
            """
        ).fetchone()
        if unknown is not None:
            raise sqlite3.IntegrityError("unmapped generic event row blocks trace migration")
    legacy_defaults: tuple[tuple[str, str], ...] = (
        ("session_id", "TEXT"),
        ("user_id", "TEXT"),
        ("graph_name", "TEXT"),
        ("tool_calls", "TEXT NOT NULL DEFAULT '[]'"),
        ("token_usage", "TEXT NOT NULL DEFAULT '{}'"),
        ("timing_ms", "INTEGER"),
        ("security_flags", "TEXT NOT NULL DEFAULT '{}'"),
        ("metadata", "TEXT NOT NULL DEFAULT '{}'"),
        ("provenance", "TEXT"),
        ("created_at", "TEXT"),
    )
    for column, ddl in legacy_defaults:
        if column not in columns:
            db.execute(f"ALTER TABLE event_journal ADD COLUMN {column} {ddl}")
    db.execute(
        """
        CREATE TABLE execution_traces_migrating (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            session_id TEXT,
            user_id TEXT,
            graph_name TEXT,
            tool_calls TEXT NOT NULL DEFAULT '[]',
            token_usage TEXT NOT NULL DEFAULT '{}',
            timing_ms INTEGER,
            security_flags TEXT NOT NULL DEFAULT '{}',
            metadata TEXT NOT NULL DEFAULT '{}',
            provenance TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            graph_run_id TEXT,
            payload_digest TEXT,
            terminal_status TEXT CHECK (terminal_status IN ('succeeded','failed','cancelled')),
            terminal_reason TEXT,
            trace_schema_version TEXT NOT NULL DEFAULT 'legacy_v0',
            prompt_evidence TEXT NOT NULL DEFAULT '[]',
            steps TEXT NOT NULL DEFAULT '[]',
            control_evidence TEXT NOT NULL DEFAULT '{}'
        )
        """
    )
    db.execute(
        """
        INSERT INTO execution_traces_migrating
            (id, tenant_id, agent_id, session_id, user_id, graph_name,
             tool_calls, token_usage, timing_ms, security_flags, metadata,
             provenance, created_at, trace_schema_version)
        SELECT id, tenant_id, agent_id, session_id, user_id, graph_name,
               COALESCE(tool_calls, '[]'), COALESCE(token_usage, '{}'), timing_ms,
               COALESCE(security_flags, '{}'), COALESCE(metadata, '{}'),
               provenance, COALESCE(created_at, datetime('now')), 'legacy_v0'
        FROM event_journal
        """
    )
    db.execute("DROP TABLE event_journal")
    db.execute("ALTER TABLE execution_traces_migrating RENAME TO execution_traces")


def _quote_sqlite_identifier(identifier: str) -> str:
    """Quote one SQLite identifier read from trusted schema metadata."""
    return '"' + identifier.replace('"', '""') + '"'


def _normalize_sqlite_schema_sql(value: str) -> str:
    # sqlite_master preserves quoted literal bytes.  Case-folding the complete
    # statement would change CHECK semantics (`'document'` != `'DOCUMENT'`).
    return " ".join(value.split())


def _sqlite_pragma_int(value: object) -> int:
    if not isinstance(value, int):
        raise sqlite3.IntegrityError("SQLite lifecycle metadata contains a non-integer key")
    return value


def _sqlite_lifecycle_objects(
    db: sqlite3.Connection,
) -> tuple[tuple[str, str, str, str], ...]:
    expected_names = (
        _SOURCE_LIFECYCLE_TABLES | _SOURCE_LIFECYCLE_INDEXES | _SOURCE_LIFECYCLE_TRIGGERS
    )
    placeholders = ", ".join("?" for _ in expected_names)
    rows = db.execute(
        f"""
        SELECT type, name, tbl_name, sql
        FROM sqlite_master
        WHERE sql IS NOT NULL
          AND (
              name IN ({placeholders})
              OR (tbl_name IN ('cell_sources', 'cell_source_revisions',
                               'cell_source_revision_cells')
                  AND type IN ('index', 'trigger'))
          )
        ORDER BY type, name
        """,
        tuple(sorted(expected_names)),
    ).fetchall()
    return tuple(
        (str(kind), str(name), str(table_name), _normalize_sqlite_schema_sql(str(sql)))
        for kind, name, table_name, sql in rows
    )


def _sqlite_foreign_key_groups(
    db: sqlite3.Connection,
) -> tuple[tuple[str, str, tuple[tuple[str, str], ...], str, str, str], ...]:
    groups: list[tuple[str, str, tuple[tuple[str, str], ...], str, str, str]] = []
    for table_name in ("cells", *sorted(_SOURCE_LIFECYCLE_TABLES)):
        rows = db.execute(
            f"PRAGMA foreign_key_list({_quote_sqlite_identifier(table_name)})"
        ).fetchall()
        grouped: dict[int, list[tuple[object, ...]]] = {}
        for row in rows:
            grouped.setdefault(_sqlite_pragma_int(row[0]), []).append(tuple(row))
        for group_rows in grouped.values():
            ordered = sorted(group_rows, key=lambda row: _sqlite_pragma_int(row[1]))
            first = ordered[0]
            groups.append(
                (
                    table_name,
                    str(first[2]),
                    tuple((str(row[3]), str(row[4])) for row in ordered),
                    str(first[5]),
                    str(first[6]),
                    str(first[7]),
                )
            )
    return tuple(sorted(groups))


_CELLS_LIFECYCLE_COLUMNS = frozenset(
    {
        "id",
        "tenant_id",
        "user_id",
        "source_id",
        "source_revision_id",
        "source_record_key",
        "content_hash",
        "visibility",
    }
)


def _sqlite_cells_lifecycle_contract(
    db: sqlite3.Connection,
) -> (
    tuple[
        tuple[tuple[str, str, int, str | None, int, int], ...],
        str,
    ]
    | None
):
    row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'cells'"
    ).fetchone()
    if row is None or not isinstance(row[0], str):
        return None
    columns: list[tuple[str, str, int, str | None, int, int]] = []
    for column in db.execute("PRAGMA table_xinfo(cells)").fetchall():
        name = column[1]
        declared_type = column[2]
        default_value = column[4]
        if not isinstance(name, str) or name not in _CELLS_LIFECYCLE_COLUMNS:
            continue
        if not isinstance(declared_type, str):
            raise sqlite3.IntegrityError(
                "SQLite Cells lifecycle metadata contains a non-text declared type"
            )
        if default_value is not None and not isinstance(default_value, str):
            raise sqlite3.IntegrityError(
                "SQLite Cells lifecycle metadata contains a non-text default"
            )
        columns.append(
            (
                name,
                declared_type,
                _sqlite_pragma_int(column[3]),
                default_value,
                _sqlite_pragma_int(column[5]),
                _sqlite_pragma_int(column[6]),
            )
        )
    normalized = _normalize_sqlite_schema_sql(row[0])
    marker = "CHECK ( (source_id IS NULL"
    offset = normalized.find(marker)
    if offset < 0:
        return None
    return tuple(sorted(columns)), normalized[offset:]


@lru_cache(maxsize=1)
def _canonical_sqlite_source_lifecycle() -> tuple[
    tuple[tuple[str, str, str, str], ...],
    tuple[tuple[str, str, tuple[tuple[str, str], ...], str, str, str], ...],
    tuple[tuple[tuple[str, str, int, str | None, int, int], ...], str],
]:
    reference = sqlite3.connect(":memory:")
    try:
        reference.execute("PRAGMA foreign_keys = ON")
        for statement in build_core_ddl():
            reference.execute(statement)
        cells_contract = _sqlite_cells_lifecycle_contract(reference)
        if cells_contract is None:
            raise RuntimeError("canonical cells lifecycle definition is missing")
        return (
            _sqlite_lifecycle_objects(reference),
            _sqlite_foreign_key_groups(reference),
            cells_contract,
        )
    finally:
        reference.close()


def _has_canonical_source_lifecycle(
    db: sqlite3.Connection,
    *,
    table_names: set[str],
) -> bool:
    """Prove the complete SQLite-owned lifecycle shape before restart."""
    if not _SOURCE_LIFECYCLE_TABLES.issubset(table_names) or "cells" not in table_names:
        return False
    expected_objects, expected_foreign_keys, expected_cells_contract = (
        _canonical_sqlite_source_lifecycle()
    )
    if _sqlite_lifecycle_objects(db) != expected_objects:
        return False
    if _sqlite_foreign_key_groups(db) != expected_foreign_keys:
        return False
    if _sqlite_cells_lifecycle_contract(db) != expected_cells_contract:
        return False
    return db.execute("PRAGMA foreign_key_check").fetchone() is None


def _sqlite_graph_enrichment_contract(
    db: sqlite3.Connection,
) -> tuple[tuple[str, str, str], ...] | None:
    """Return every private graph aggregate object for exact local verification."""
    names = (
        "graph_enrichment_jobs",
        "graph_enrichment_batches",
        "graph_enrichment_batch_cells",
        "graph_enrichment_batch_edges",
        "graph_enrichment_heads",
        "idx_graph_enrichment_jobs_claim",
        "idx_graph_enrichment_batches_source",
        "graph_enrichment_batches_no_update",
        "graph_enrichment_batch_cells_no_update",
        "graph_enrichment_batch_edges_no_update",
    )
    rows = db.execute(
        """
        SELECT type, name, sql
        FROM sqlite_master
        WHERE name IN ({})
           OR name GLOB 'graph_enrichment_*'
           OR name GLOB 'idx_graph_enrichment_*'
        ORDER BY type, name
        """.format(", ".join("?" for _ in names)),
        names,
    ).fetchall()
    if len(rows) != len(names) or any(not isinstance(row[2], str) for row in rows):
        return None
    return tuple(
        (str(row[0]), str(row[1]), _normalize_sqlite_schema_sql(str(row[2]))) for row in rows
    )


@lru_cache(maxsize=1)
def _canonical_sqlite_graph_enrichment_contract() -> tuple[tuple[str, str, str], ...]:
    """Build the canonical local job contract from the authoritative SQLite DDL."""
    reference = sqlite3.connect(":memory:")
    try:
        for statement in build_core_ddl():
            reference.execute(statement)
        contract = _sqlite_graph_enrichment_contract(reference)
        if contract is None:
            raise RuntimeError("canonical graph-enrichment SQLite schema is missing")
        return contract
    finally:
        reference.close()


def validate_graph_enrichment_jobs_schema(db: sqlite3.Connection) -> None:
    """Fail closed unless every local graph-enrichment schema detail is canonical."""
    if _sqlite_graph_enrichment_contract(db) != _canonical_sqlite_graph_enrichment_contract():
        raise sqlite3.IntegrityError("SQLite graph-enrichment schema is incomplete or malformed")


def reject_legacy_documentation_for_clean_start(db: sqlite3.Connection) -> None:
    """Stop before schema writes when a local database contains legacy docs.

    A complete canonical aggregate is an already-cut-over database and remains
    restartable.  Any earlier documentation Cell or source inventory has no
    local adoption path: the user must start with a clean database.
    """
    schema_objects = {
        str(row[0]): str(row[1])
        for row in db.execute("SELECT name, type FROM sqlite_master").fetchall()
    }
    table_names = {name for name, kind in schema_objects.items() if kind == "table"}
    marker = None
    if "schema_meta" in table_names:
        marker_row = db.execute(
            "SELECT value FROM schema_meta WHERE key = ?",
            ("canonical_document_clean_start",),
        ).fetchone()
        marker = str(marker_row[0]) if marker_row is not None else None
    if marker == "v1" and _has_canonical_source_lifecycle(db, table_names=table_names):
        return

    for cell_table in ("cells", "knowledge_nodes"):
        if cell_table not in table_names:
            continue
        columns = {
            str(row[1])
            for row in db.execute(
                f"PRAGMA table_info({_quote_sqlite_identifier(cell_table)})"
            ).fetchall()
        }
        predicates: list[str] = []
        if "tenant_id" in columns:
            predicates.append("tenant_id = '_doc'")
        if "cell_kind" in columns:
            predicates.append("cell_kind = 'documentation'")
        if "node_kind" in columns:
            predicates.append("node_kind = 'documentation'")
        if "source_type" in columns:
            predicates.append("source_type IN ('document', 'documentation')")
        if predicates:
            legacy_cell = db.execute(
                f"SELECT 1 FROM {_quote_sqlite_identifier(cell_table)} "
                f"WHERE {' OR '.join(predicates)} LIMIT 1"
            ).fetchone()
            if legacy_cell is not None:
                raise sqlite3.IntegrityError(
                    "legacy documentation cells block canonical clean start"
                )

    for table_name in (
        "cell_sources",
        "cell_source_revisions",
        "cell_source_revision_cells",
    ):
        if table_name in schema_objects:
            raise sqlite3.IntegrityError("legacy source inventory blocks canonical clean start")


def _drop_legacy_source_id_indexes(db: sqlite3.Connection) -> None:
    """Remove indexes bound to the released pre-lifecycle source-id meaning."""
    index_rows = db.execute(
        "SELECT name, sql FROM sqlite_master "
        "WHERE type = 'index' AND tbl_name = 'cells' AND sql IS NOT NULL"
    ).fetchall()
    for index_name, index_sql in index_rows:
        if not isinstance(index_name, str) or not isinstance(index_sql, str):
            continue
        if re.search(r"\bsource_id\b", index_sql) is not None:
            db.execute(f"DROP INDEX {_quote_sqlite_identifier(index_name)}")


def _move_legacy_cells_source_id_to_source_ref(
    db: sqlite3.Connection,
    *,
    cells_columns: set[str],
) -> None:
    """Clear the released source-id meaning before installing aggregate provenance."""
    has_revision = "source_revision_id" in cells_columns
    has_record_key = "source_record_key" in cells_columns
    if "source_id" not in cells_columns or (has_revision and has_record_key):
        return
    if has_revision or has_record_key:
        raise sqlite3.IntegrityError("cells contains partial source lifecycle provenance")

    db.execute("SAVEPOINT source_ref_cutover")
    try:
        has_source_ref = "source_ref" in cells_columns
        if has_source_ref:
            conflict = db.execute(
                "SELECT 1 FROM cells "
                "WHERE source_id IS NOT NULL AND source_ref IS NOT NULL AND source_id <> source_ref "
                "LIMIT 1"
            ).fetchone()
            if conflict is not None:
                raise sqlite3.IntegrityError("conflicting source provenance")
            db.execute("UPDATE cells SET source_ref = source_id WHERE source_ref IS NULL")
            _drop_legacy_source_id_indexes(db)
            db.execute("ALTER TABLE cells DROP COLUMN source_id")
        else:
            _drop_legacy_source_id_indexes(db)
            db.execute("ALTER TABLE cells RENAME COLUMN source_id TO source_ref")
    except Exception:
        db.execute("ROLLBACK TO source_ref_cutover")
        db.execute("RELEASE source_ref_cutover")
        raise
    db.execute("RELEASE source_ref_cutover")


def apply_preflight_renames(db: sqlite3.Connection) -> None:
    """Rename legacy tables/columns to canonical names, in place.

    Idempotent: only acts on objects that still exist under the legacy
    name, so it is a no-op on a fresh database or one already migrated.
    """
    existing = {
        row[0]
        for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    for legacy_domain_table in ("catalog_taxonomy", "gardener_pending"):
        if legacy_domain_table in existing:
            has_rows = db.execute(f"SELECT 1 FROM {legacy_domain_table} LIMIT 1").fetchone()
            if has_rows is not None:
                raise sqlite3.IntegrityError(
                    f"legacy {legacy_domain_table} contains data; Commerce migration required"
                )
            db.execute(f"DROP TABLE {legacy_domain_table}")
            existing.discard(legacy_domain_table)
    for old, new in _TABLE_RENAMES:
        if old in existing and new in existing:
            raise sqlite3.IntegrityError(f"parallel legacy {old} and canonical {new}")
        if old in existing and new not in existing:
            db.execute(f"ALTER TABLE {old} RENAME TO {new}")
            existing.discard(old)
            existing.add(new)

    if "cell_edges" in existing:
        edge_columns = {row[1] for row in db.execute("PRAGMA table_info(cell_edges)").fetchall()}
        if "edge_id" not in edge_columns:
            raise sqlite3.IntegrityError(
                "legacy cell_edges requires the offline CellEdge migration; "
                "runtime bootstrap does not retain or rename legacy graph data"
            )

    if "event_journal" in existing:
        if "execution_traces" in existing:
            raise sqlite3.IntegrityError("both legacy and canonical trace tables exist")
        _rebuild_legacy_trace_table(db)
        existing.discard("event_journal")
        existing.add("execution_traces")

    if "episodic_events" in existing:
        if "conversation_records" in existing:
            raise sqlite3.IntegrityError("both legacy and canonical conversation tables exist")
        _migrate_legacy_conversation_records(db)
        existing.discard("episodic_events")
        existing.add("conversation_records")

    for table, old_col, new_col in _COLUMN_RENAMES:
        if table not in existing:
            continue
        columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}
        if old_col in columns and new_col not in columns:
            db.execute(f"ALTER TABLE {table} RENAME COLUMN {old_col} TO {new_col}")

    if "execution_traces" in existing:
        trace_columns = {
            row[1] for row in db.execute("PRAGMA table_info(execution_traces)").fetchall()
        }
        for column, ddl in _EXECUTION_TRACE_COLUMNS:
            if column not in trace_columns:
                db.execute(f"ALTER TABLE execution_traces ADD COLUMN {column} {ddl}")

    if "cells" in existing:
        cells_columns = {str(row[1]) for row in db.execute("PRAGMA table_info(cells)").fetchall()}
        _move_legacy_cells_source_id_to_source_ref(db, cells_columns=cells_columns)
        cells_columns = {str(row[1]) for row in db.execute("PRAGMA table_info(cells)").fetchall()}
        if "content_hash" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN content_hash TEXT")
        if "source_ref" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN source_ref TEXT")
        if "source_id" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN source_id TEXT")
        if "source_revision_id" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN source_revision_id TEXT")
        if "source_record_key" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN source_record_key TEXT")
        if "confidence" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN confidence REAL NOT NULL DEFAULT 0.5")
        if "visibility" not in cells_columns:
            db.execute("ALTER TABLE cells ADD COLUMN visibility TEXT NOT NULL DEFAULT 'tenant'")


def ensure_cell_source_lifecycle_cells(db: sqlite3.Connection) -> None:
    """Rebuild pre-v16 Cells so lifecycle provenance has its real constraints."""
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='cells'").fetchone()
    if row is None:
        return
    table_names = {
        str(entry[0])
        for entry in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if _has_canonical_source_lifecycle(db, table_names=table_names):
        return
    columns = {entry[1] for entry in db.execute("PRAGMA table_info(cells)").fetchall()}
    required = {"source_id", "source_revision_id", "source_record_key"}
    if not required.issubset(columns):
        raise sqlite3.IntegrityError("cells lifecycle provenance columns are incomplete")
    malformed = db.execute(
        """
        SELECT 1 FROM cells
        WHERE NOT (
            (source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
            OR (source_id IS NOT NULL AND source_revision_id IS NOT NULL AND source_record_key IS NOT NULL)
        )
        LIMIT 1
        """
    ).fetchone()
    if malformed is not None:
        raise sqlite3.IntegrityError("cells contains partial source lifecycle provenance")
    # Replacing a SQLite table while foreign keys are enabled either fails for
    # RESTRICT dependents or applies ON DELETE actions to CASCADE dependents.
    # Disable enforcement only for the atomic physical swap, then prove every
    # dependent still resolves to the replacement table before committing.
    foreign_keys_enabled = bool(db.execute("PRAGMA foreign_keys").fetchone()[0])
    if foreign_keys_enabled:
        db.commit()
        db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        # The manifest guard references ``cells`` in its body. SQLite validates
        # that body while renaming the replacement table, so recreate it against
        # the new physical table within the same transaction.
        db.execute("DROP TRIGGER IF EXISTS cell_source_revision_cells_provenance_insert_guard")
        db.execute(
            """
            CREATE TABLE cells_lifecycle_migrating (
                id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT,
                cell_kind TEXT DEFAULT 'concept', source_type TEXT, source_id TEXT,
                source_revision_id TEXT, source_record_key TEXT, source_ref TEXT,
                title TEXT, content TEXT NOT NULL, struct_data TEXT, keywords_text TEXT,
                scope_path TEXT, content_hash TEXT NOT NULL, confidence REAL NOT NULL DEFAULT 0.5,
                visibility TEXT NOT NULL DEFAULT 'tenant' CHECK (visibility IN ('private','tenant','public')),
                created_at TEXT DEFAULT (datetime('now')), updated_at TEXT DEFAULT (datetime('now')),
                CHECK ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                    OR (source_id IS NOT NULL AND source_revision_id IS NOT NULL AND source_record_key IS NOT NULL)),
                UNIQUE (tenant_id, source_id, source_revision_id, source_record_key, id, content_hash),
                FOREIGN KEY (tenant_id, source_id, source_revision_id)
                    REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                    DEFERRABLE INITIALLY DEFERRED
            )
            """
        )
        copy_columns = (
            "id, tenant_id, user_id, cell_kind, source_type, source_id, source_revision_id, "
            "source_record_key, source_ref, title, content, struct_data, keywords_text, scope_path, "
            "content_hash, confidence, visibility, created_at, updated_at"
        )
        db.execute(
            f"INSERT INTO cells_lifecycle_migrating ({copy_columns}) SELECT {copy_columns} FROM cells"
        )
        db.execute("DROP TABLE cells")
        db.execute("ALTER TABLE cells_lifecycle_migrating RENAME TO cells")
        db.execute("CREATE INDEX idx_cells_tenant ON cells (tenant_id)")
        db.execute("CREATE UNIQUE INDEX idx_cells_tenant_id ON cells (tenant_id, id)")
        db.execute("CREATE INDEX idx_cells_tenant_scope ON cells (tenant_id, scope_path)")
        db.execute(
            "CREATE INDEX idx_cells_source_revision ON cells (tenant_id, source_id, source_revision_id)"
        )
        db.execute(
            """
            CREATE TRIGGER cell_source_revision_cells_provenance_insert_guard
            BEFORE INSERT ON cell_source_revision_cells
            WHEN NOT EXISTS (
                SELECT 1 FROM cells
                WHERE tenant_id = NEW.tenant_id
                  AND source_id = NEW.source_id
                  AND source_revision_id = NEW.revision_id
                  AND source_record_key = NEW.record_key
                  AND id = NEW.cell_id
                  AND content_hash = NEW.content_hash
            )
            BEGIN
                SELECT RAISE(ABORT, 'manifest Cell provenance does not match its source revision');
            END
            """
        )
        db.execute(
            """
            CREATE TRIGGER cells_source_managed_immutable_guard
            BEFORE UPDATE ON cells
            WHEN OLD.source_id IS NOT NULL
              OR OLD.source_revision_id IS NOT NULL
              OR OLD.source_record_key IS NOT NULL
            BEGIN
                SELECT CASE WHEN
                    NEW.id IS NOT OLD.id
                    OR NEW.tenant_id IS NOT OLD.tenant_id
                    OR NEW.user_id IS NOT OLD.user_id
                    OR NEW.cell_kind IS NOT OLD.cell_kind
                    OR NEW.source_type IS NOT OLD.source_type
                    OR NEW.source_ref IS NOT OLD.source_ref
                    OR NEW.title IS NOT OLD.title
                    OR NEW.content IS NOT OLD.content
                    OR NEW.struct_data IS NOT OLD.struct_data
                    OR NEW.keywords_text IS NOT OLD.keywords_text
                    OR NEW.content_hash IS NOT OLD.content_hash
                    OR NEW.scope_path IS NOT OLD.scope_path
                    OR NEW.confidence IS NOT OLD.confidence
                    OR NEW.visibility IS NOT OLD.visibility
                    OR NEW.source_id IS NOT OLD.source_id
                    OR NEW.source_revision_id IS NOT OLD.source_revision_id
                    OR NEW.source_record_key IS NOT OLD.source_record_key
                THEN RAISE(ABORT, 'source-managed Cell mutation requires lifecycle replacement')
                END;
            END
            """
        )
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise sqlite3.IntegrityError("Cells lifecycle rebuild violates a dependent foreign key")
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        if foreign_keys_enabled:
            db.execute("PRAGMA foreign_keys = ON")


def ensure_cell_visibility_guards(db: sqlite3.Connection) -> None:
    """Enforce the closed ACL domain on upgraded SQLite tables."""
    db.executescript(
        """
        CREATE TRIGGER IF NOT EXISTS cells_visibility_insert_guard
        BEFORE INSERT ON cells
        WHEN NEW.visibility NOT IN ('private','tenant','public')
        BEGIN
            SELECT RAISE(ABORT, 'invalid cell visibility');
        END;
        CREATE TRIGGER IF NOT EXISTS cells_visibility_update_guard
        BEFORE UPDATE OF visibility ON cells
        WHEN NEW.visibility NOT IN ('private','tenant','public')
        BEGIN
            SELECT RAISE(ABORT, 'invalid cell visibility');
        END;
        """
    )


def ensure_cell_kind_guards(db: sqlite3.Connection) -> None:
    """Enforce the canonical CellKind domain on upgraded SQLite tables."""
    allowed = ", ".join(repr(kind) for kind in sorted(CELL_KINDS))
    db.executescript(
        f"""
        CREATE TRIGGER IF NOT EXISTS cells_cell_kind_insert_guard
        BEFORE INSERT ON cells
        WHEN NEW.cell_kind NOT IN ({allowed})
        BEGIN
            SELECT RAISE(ABORT, 'invalid cell kind');
        END;
        CREATE TRIGGER IF NOT EXISTS cells_cell_kind_update_guard
        BEFORE UPDATE OF cell_kind ON cells
        WHEN NEW.cell_kind NOT IN ({allowed})
        BEGIN
            SELECT RAISE(ABORT, 'invalid cell kind');
        END;
        """
    )


def ensure_source_type_guards(db: sqlite3.Connection) -> None:
    """Enforce the bounded source-type domain on SQLite."""
    db.executescript(
        """
        CREATE TRIGGER IF NOT EXISTS cells_source_type_insert_guard
        BEFORE INSERT ON cells
        WHEN NEW.source_type IS NOT NULL
             AND (length(NEW.source_type) < 1 OR length(NEW.source_type) > 128)
        BEGIN
            SELECT RAISE(ABORT, 'invalid cell source type');
        END;
        CREATE TRIGGER IF NOT EXISTS cells_source_type_update_guard
        BEFORE UPDATE OF source_type ON cells
        WHEN NEW.source_type IS NOT NULL
             AND (length(NEW.source_type) < 1 OR length(NEW.source_type) > 128)
        BEGIN
            SELECT RAISE(ABORT, 'invalid cell source type');
        END;
        """
    )


def apply_documentation_visibility_migration(db: sqlite3.Connection) -> JsonDict:
    """Reconcile legacy documentation visibility once and retain its immutable receipt."""
    receipt_key = "migration_0013_documentation_visibility"
    existing = db.execute("SELECT value FROM schema_meta WHERE key = ?", (receipt_key,)).fetchone()
    if existing is not None:
        decoded: object = json.loads(str(existing[0]))
        expected_keys = {"matched", "updated", "residual", "out_of_scope_changed"}
        if not is_json_dict(decoded) or set(decoded) != expected_keys:
            raise sqlite3.IntegrityError("invalid documentation visibility migration receipt")
        counts: dict[str, int] = {}
        for key in expected_keys:
            value = decoded.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise sqlite3.IntegrityError("invalid documentation visibility migration receipt")
            counts[key] = value
        if (
            counts["updated"] != counts["matched"]
            or counts["residual"] != 0
            or counts["out_of_scope_changed"] != 0
        ):
            raise sqlite3.IntegrityError("invalid documentation visibility migration receipt")
        return JsonDict(counts)

    predicate = "tenant_id = '_doc' AND visibility = 'internal'"
    target_ids = {
        str(row[0]) for row in db.execute(f"SELECT id FROM cells WHERE {predicate}").fetchall()
    }
    affected_ids = {
        str(row[0])
        for row in db.execute(
            f"UPDATE cells SET visibility = 'tenant' WHERE {predicate} RETURNING id"
        ).fetchall()
    }
    residual = int(db.execute(f"SELECT COUNT(*) FROM cells WHERE {predicate}").fetchone()[0])
    receipt: JsonDict = {
        "matched": len(target_ids),
        "updated": len(affected_ids),
        "residual": residual,
        "out_of_scope_changed": len(affected_ids - target_ids),
    }
    if (
        receipt["updated"] != receipt["matched"]
        or residual != 0
        or receipt["out_of_scope_changed"] != 0
    ):
        raise sqlite3.IntegrityError("documentation visibility migration verification failed")
    db.execute(
        "INSERT INTO schema_meta (key, value) VALUES (?, ?)",
        (receipt_key, json.dumps(receipt, sort_keys=True)),
    )
    return receipt


def apply_documentation_cell_kind_migration(db: sqlite3.Connection) -> JsonDict:
    """Repair legacy `_doc` document kinds with immutable evidence."""
    receipt_key = "migration_0014_documentation_cell_kind"
    existing = db.execute("SELECT value FROM schema_meta WHERE key = ?", (receipt_key,)).fetchone()
    if existing is not None:
        decoded: object = json.loads(str(existing[0]))
        expected_keys = {"matched", "updated", "residual", "out_of_scope_changed"}
        if not is_json_dict(decoded) or set(decoded) != expected_keys:
            raise sqlite3.IntegrityError("invalid documentation cell kind migration receipt")
        counts: dict[str, int] = {}
        for key in expected_keys:
            value = decoded.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise sqlite3.IntegrityError("invalid documentation cell kind migration receipt")
            counts[key] = value
        if (
            counts["updated"] != counts["matched"]
            or counts["residual"] != 0
            or counts["out_of_scope_changed"] != 0
        ):
            raise sqlite3.IntegrityError("invalid documentation cell kind migration receipt")
        return JsonDict(counts)

    predicate = (
        "tenant_id = '_doc' AND (cell_kind = 'document' OR cell_kind = 'documentation') "
        "AND (cell_kind = 'document' OR source_type <> 'documentation' "
        "OR source_type IS NULL OR visibility <> 'tenant' OR visibility IS NULL)"
    )
    target_ids = {
        str(row[0]) for row in db.execute(f"SELECT id FROM cells WHERE {predicate}").fetchall()
    }
    affected_ids = {
        str(row[0])
        for row in db.execute(
            f"UPDATE cells SET cell_kind = 'documentation', source_type = 'documentation', visibility = 'tenant' "
            f"WHERE {predicate} RETURNING id"
        ).fetchall()
    }
    residual = int(db.execute(f"SELECT COUNT(*) FROM cells WHERE {predicate}").fetchone()[0])
    receipt: JsonDict = {
        "matched": len(target_ids),
        "updated": len(affected_ids),
        "residual": residual,
        "out_of_scope_changed": len(affected_ids - target_ids),
    }
    if (
        receipt["updated"] != receipt["matched"]
        or residual != 0
        or receipt["out_of_scope_changed"] != 0
    ):
        raise sqlite3.IntegrityError("documentation cell kind migration verification failed")
    db.execute(
        "INSERT INTO schema_meta (key, value) VALUES (?, ?)",
        (receipt_key, json.dumps(receipt, sort_keys=True)),
    )
    return receipt


def apply_udb_digest_upgrade(db: sqlite3.Connection) -> None:
    """Fail closed for legacy UDB mutation rows that lack command digests."""
    for table in ("debug_case_mitigations", "debug_case_transitions"):
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
        if exists is None:
            continue
        columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}
        if "canonical_digest" not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN canonical_digest TEXT NOT NULL DEFAULT ''")


def _migrate_legacy_conversation_records(db: sqlite3.Connection) -> None:
    """Migrate recognized legacy rows without guessing modern provenance."""
    db.execute(
        """
        CREATE TABLE conversation_records_migrating (
            record_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            session_id TEXT,
            role TEXT NOT NULL,
            kind TEXT NOT NULL,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            graph_run_id TEXT,
            metadata_version INTEGER NOT NULL CHECK (metadata_version = 1),
            idempotency_key TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, idempotency_key)
        )
        """
    )
    rows = db.execute(
        """
        SELECT id, tenant_id, user_id, session_id, content, metadata, created_at
        FROM episodic_events ORDER BY tenant_id, id
        """
    ).fetchall()
    source_identities: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        record_id, tenant_id, user_id, session_id, content, metadata_raw, created_at = row
        if not all(
            isinstance(value, str) and value for value in (record_id, tenant_id, user_id, content)
        ):
            raise sqlite3.IntegrityError("malformed legacy conversation row blocks migration")
        try:
            UUID(record_id)
            metadata_decoded: object = json.loads(metadata_raw or "{}")
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise sqlite3.IntegrityError(
                "malformed legacy conversation row blocks migration"
            ) from exc
        if not is_json_dict(metadata_decoded):
            raise sqlite3.IntegrityError("legacy conversation metadata must be an object")
        metadata_value: JsonDict = metadata_decoded
        migration_metadata = metadata_value.get("_conversation_migration")
        migration_fields: JsonDict = migration_metadata if is_json_dict(migration_metadata) else {}
        role_value = migration_fields.get("role", "legacy")
        kind_value = migration_fields.get("kind", "legacy_import")
        idempotency_value = migration_fields.get("idempotency_key", f"legacy:{record_id}")
        if not isinstance(role_value, str) or role_value not in {
            "user",
            "assistant",
            "system",
            "tool",
            "legacy",
        }:
            raise sqlite3.IntegrityError("invalid migrated conversation role")
        if not isinstance(kind_value, str) or kind_value not in {
            "message",
            "turn_summary",
            "conversation_note",
            "legacy_import",
        }:
            raise sqlite3.IntegrityError("invalid migrated conversation kind")
        if not isinstance(idempotency_value, str) or not idempotency_value:
            raise sqlite3.IntegrityError("invalid migrated conversation idempotency key")
        content_hash = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
        source_identities.setdefault(tenant_id, []).append((record_id, content_hash))
        candidate_source_hash = metadata_value.get("source_hash")
        source_hash = (
            candidate_source_hash
            if isinstance(candidate_source_hash, str)
            and re.fullmatch(r"sha256:[0-9a-f]{64}", candidate_source_hash)
            else content_hash
        )
        candidate_run = metadata_value.get("graph_run_id")
        graph_run_id: str | None = None
        if isinstance(candidate_run, str) and candidate_run:
            try:
                graph_run_id = str(UUID(candidate_run))
            except ValueError:
                graph_run_id = None
        db.execute(
            """
            INSERT INTO conversation_records_migrating
                (record_id, tenant_id, user_id, session_id, role, kind, content,
                 content_hash, source_hash, graph_run_id, metadata_version,
                 idempotency_key, metadata, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                record_id,
                tenant_id,
                user_id,
                session_id,
                role_value,
                kind_value,
                content,
                content_hash,
                source_hash,
                graph_run_id,
                idempotency_value,
                json.dumps(
                    {
                        key: value
                        for key, value in metadata_value.items()
                        if key != "_conversation_migration"
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                created_at,
            ),
        )
    db.execute("DROP TABLE episodic_events")
    db.execute("DROP TABLE IF EXISTS vec_episodic_events")
    db.execute("ALTER TABLE conversation_records_migrating RENAME TO conversation_records")

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS conversation_migration_receipts (
            migration_id TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            source_count INTEGER NOT NULL,
            target_count INTEGER NOT NULL,
            source_digest TEXT NOT NULL,
            target_digest TEXT NOT NULL,
            completed_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (migration_id, tenant_id),
            CHECK (source_count = target_count),
            CHECK (source_digest = target_digest)
        )
        """
    )
    tenants = db.execute(
        "SELECT DISTINCT tenant_id FROM conversation_records ORDER BY tenant_id"
    ).fetchall()
    for (tenant_id,) in tenants:
        target_identities = db.execute(
            """
            SELECT record_id, content_hash FROM conversation_records
            WHERE tenant_id = ? ORDER BY record_id
            """,
            (tenant_id,),
        ).fetchall()
        source_rows = sorted(source_identities.get(tenant_id, []))
        target_rows = [
            (str(record_id), str(content_hash)) for record_id, content_hash in target_identities
        ]
        source_body = "|".join(
            f"{tenant_id}:{record_id}:{content_hash.removeprefix('sha256:')}"
            for record_id, content_hash in source_rows
        )
        target_body = "|".join(
            f"{tenant_id}:{record_id}:{content_hash.removeprefix('sha256:')}"
            for record_id, content_hash in target_rows
        )
        source_digest = hashlib.sha256(source_body.encode("utf-8")).hexdigest()
        target_digest = hashlib.sha256(target_body.encode("utf-8")).hexdigest()
        if len(source_rows) != len(target_rows) or source_digest != target_digest:
            raise sqlite3.IntegrityError("conversation migration reconciliation mismatch")
        db.execute(
            """
            INSERT INTO conversation_migration_receipts
                (migration_id, tenant_id, source_count, target_count,
                 source_digest, target_digest)
            VALUES ('contextunity.conversation-history/v1', ?, ?, ?, ?, ?)
            """,
            (
                tenant_id,
                len(source_rows),
                len(target_rows),
                source_digest,
                target_digest,
            ),
        )


def build_core_ddl() -> list[str]:
    """Core table DDL statements (idempotent)."""
    return [
        # Schema version tracking
        """
        CREATE TABLE IF NOT EXISTS schema_meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """,
        # Blackboard (Flat Memory) — UUID record API matching Postgres
        """
        CREATE TABLE IF NOT EXISTS blackboard (
            id          TEXT PRIMARY KEY,
            tenant_id   TEXT NOT NULL,
            scope_path  TEXT NOT NULL,
            content     TEXT NOT NULL,
            metadata    TEXT,
            ttl_until   TEXT,
            created_by  TEXT,
            created_at  TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_bb_tenant ON blackboard (tenant_id)",
        "CREATE INDEX IF NOT EXISTS idx_bb_scope ON blackboard (scope_path)",
        # BrainCells
        """
        CREATE TABLE IF NOT EXISTS cells (
            id                 TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            user_id            TEXT,
            cell_kind          TEXT DEFAULT 'concept',
            source_type        TEXT,
            source_id          TEXT,
            source_revision_id TEXT,
            source_record_key  TEXT,
            source_ref         TEXT,
            title              TEXT,
            content            TEXT NOT NULL,
            struct_data        TEXT,
            keywords_text      TEXT,
            scope_path         TEXT,
            content_hash       TEXT NOT NULL,
            confidence         REAL NOT NULL DEFAULT 0.5,
            visibility         TEXT NOT NULL DEFAULT 'tenant' CHECK (visibility IN ('private','tenant','public')),
            created_at         TEXT DEFAULT (datetime('now')),
            updated_at         TEXT DEFAULT (datetime('now')),
            CHECK (
                (source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                OR (source_id IS NOT NULL AND source_revision_id IS NOT NULL AND source_record_key IS NOT NULL)
            ),
            UNIQUE (tenant_id, source_id, source_revision_id, source_record_key, id, content_hash),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cells_tenant ON cells (tenant_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_cells_tenant_id ON cells (tenant_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_cells_tenant_scope ON cells (tenant_id, scope_path)",
        "CREATE INDEX IF NOT EXISTS idx_cells_source_revision ON cells (tenant_id, source_id, source_revision_id)",
        """
        CREATE TABLE IF NOT EXISTS cell_sources (
            source_id            TEXT PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            user_id              TEXT,
            identity_hash        TEXT NOT NULL,
            source_family        TEXT NOT NULL CHECK (source_family IN ('ingestion','documentation')),
            ingestion_kind       TEXT CHECK (ingestion_kind IS NULL OR ingestion_kind IN ('knowledge','book','qa','video','web')),
            source_key           TEXT NOT NULL,
            scope_path           TEXT,
            visibility           TEXT NOT NULL CHECK (visibility IN ('tenant','user')),
            owner_source_type    TEXT NOT NULL,
            state                TEXT NOT NULL CHECK (state IN ('active','deleted','purged')),
            current_revision_id  TEXT,
            revision_number      INTEGER NOT NULL CHECK (revision_number >= 0),
            created_at           TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at           TEXT NOT NULL DEFAULT (datetime('now')),
            deleted_at           TEXT,
            purged_at            TEXT,
            UNIQUE (tenant_id, identity_hash),
            UNIQUE (tenant_id, source_id),
            CHECK (
                (source_family = 'documentation' AND ingestion_kind IS NULL)
                OR (source_family = 'ingestion' AND ingestion_kind IS NOT NULL)
            ),
            FOREIGN KEY (tenant_id, source_id, current_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_sources_lookup ON cell_sources (tenant_id, source_family, ingestion_kind, source_key)",
        """
        CREATE TABLE IF NOT EXISTS cell_source_revisions (
            revision_id                  TEXT PRIMARY KEY,
            source_id                    TEXT NOT NULL,
            tenant_id                    TEXT NOT NULL,
            revision_number              INTEGER NOT NULL CHECK (revision_number >= 1),
            operation_id                 TEXT NOT NULL,
            command_hash                 TEXT NOT NULL,
            operation_kind               TEXT NOT NULL CHECK (operation_kind IN ('ingest','delete','purge','reactivate')),
            normalization_profile_id      TEXT NOT NULL,
            normalization_profile_version TEXT NOT NULL,
            producer_source_type          TEXT NOT NULL,
            resolved_adapter_name         TEXT,
            resolved_adapter_version      TEXT,
            resolved_adapter_digest       TEXT,
            manifest_hash                 TEXT NOT NULL,
            applied_outcome               TEXT NOT NULL CHECK (applied_outcome IN ('created','replaced','reactivated','deleted','purged')),
            result_state                  TEXT NOT NULL CHECK (result_state IN ('active','deleted','purged')),
            previous_revision_id          TEXT,
            record_count                  INTEGER NOT NULL CHECK (record_count >= 0 AND record_count <= 10000),
            embedding_jobs_queued         INTEGER NOT NULL DEFAULT 0 CHECK (embedding_jobs_queued >= 0),
            accepted_at                   TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (source_id, revision_number),
            UNIQUE (tenant_id, source_id, revision_id),
            FOREIGN KEY (tenant_id, source_id)
                REFERENCES cell_sources(tenant_id, source_id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_source_revisions_source ON cell_source_revisions (tenant_id, source_id, revision_number)",
        """
        CREATE TABLE IF NOT EXISTS cell_source_revision_cells (
            tenant_id    TEXT NOT NULL,
            source_id    TEXT NOT NULL,
            revision_id  TEXT NOT NULL,
            ordinal      INTEGER NOT NULL CHECK (ordinal >= 0),
            record_key   TEXT NOT NULL,
            cell_id      TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            reference_label TEXT,
            reference_locator TEXT,
            reference_anchor TEXT,
            adapter_detail BLOB,
            PRIMARY KEY (revision_id, ordinal),
            UNIQUE (revision_id, record_key),
            UNIQUE (revision_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)
                REFERENCES cells(
                    tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
                ) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_source_revision_cells_source ON cell_source_revision_cells (tenant_id, source_id, revision_id)",
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_provenance_insert_guard
        BEFORE INSERT ON cell_source_revision_cells
        WHEN NOT EXISTS (
            SELECT 1 FROM cells
            WHERE tenant_id = NEW.tenant_id
              AND source_id = NEW.source_id
              AND source_revision_id = NEW.revision_id
              AND source_record_key = NEW.record_key
              AND id = NEW.cell_id
              AND content_hash = NEW.content_hash
        )
        BEGIN
            SELECT RAISE(ABORT, 'manifest Cell provenance does not match its source revision');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cells_source_managed_immutable_guard
        BEFORE UPDATE ON cells
        WHEN OLD.source_id IS NOT NULL
          OR OLD.source_revision_id IS NOT NULL
          OR OLD.source_record_key IS NOT NULL
        BEGIN
            SELECT CASE WHEN
                NEW.id IS NOT OLD.id
                OR NEW.tenant_id IS NOT OLD.tenant_id
                OR NEW.user_id IS NOT OLD.user_id
                OR NEW.cell_kind IS NOT OLD.cell_kind
                OR NEW.source_type IS NOT OLD.source_type
                OR NEW.source_ref IS NOT OLD.source_ref
                OR NEW.title IS NOT OLD.title
                OR NEW.content IS NOT OLD.content
                OR NEW.struct_data IS NOT OLD.struct_data
                OR NEW.keywords_text IS NOT OLD.keywords_text
                OR NEW.content_hash IS NOT OLD.content_hash
                OR NEW.scope_path IS NOT OLD.scope_path
                OR NEW.confidence IS NOT OLD.confidence
                OR NEW.visibility IS NOT OLD.visibility
                OR NEW.source_id IS NOT OLD.source_id
                OR NEW.source_revision_id IS NOT OLD.source_revision_id
                OR NEW.source_record_key IS NOT OLD.source_record_key
            THEN RAISE(ABORT, 'source-managed Cell mutation requires lifecycle replacement')
            END;
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_update
        BEFORE UPDATE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_delete
        BEFORE DELETE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_update
        BEFORE UPDATE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_delete
        BEFORE DELETE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_embedding_jobs (
            job_id          TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            cell_id         TEXT NOT NULL,
            content_hash    TEXT NOT NULL,
            profile         TEXT NOT NULL,
            status          TEXT NOT NULL CHECK (status IN ('pending','processing','ready','failed','skipped')),
            attempt         INTEGER NOT NULL DEFAULT 0,
            lease_id        TEXT,
            lease_until     TEXT,
            error_code      TEXT,
            idempotency_key TEXT NOT NULL UNIQUE,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (cell_id) REFERENCES cells(id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_embedding_jobs_claim ON cell_embedding_jobs (tenant_id, status, lease_until)",
        # Graph batch mappings reference immutable edge revisions. Define the
        # canonical revision table before any mapping DDL names that FK.
        """
        CREATE TABLE IF NOT EXISTS cell_edge_revisions (
            tenant_id TEXT NOT NULL, edge_id TEXT NOT NULL, revision_id TEXT NOT NULL,
            revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
            source_cell_id TEXT NOT NULL, target_cell_id TEXT NOT NULL, relation TEXT NOT NULL,
            weight REAL NOT NULL CHECK (weight >= 0.0 AND weight <= 1.0), evidence_refs TEXT NOT NULL,
            review TEXT NOT NULL, origin TEXT NOT NULL CHECK (origin IN ('api','ingestion','migration')),
            content_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, edge_id, revision_id), UNIQUE (tenant_id, edge_id, revision_number),
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_jobs (
            job_id             TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            operation_id       TEXT NOT NULL,
            semantic_digest    TEXT NOT NULL CHECK (
                length(semantic_digest) = 64
                AND semantic_digest NOT GLOB '*[^0-9a-f]*'
            ),
            extractor_id       TEXT NOT NULL CHECK (length(extractor_id) BETWEEN 1 AND 128),
            snapshot_digest    TEXT NOT NULL CHECK (
                length(snapshot_digest) = 64
                AND snapshot_digest NOT GLOB '*[^0-9a-f]*'
            ),
            retry_limit        INTEGER NOT NULL CHECK (retry_limit BETWEEN 0 AND 3),
            state              TEXT NOT NULL CHECK (
                state IN ('queued','claimed','publishing','published','skipped','failed')
            ),
            attempt            INTEGER NOT NULL DEFAULT 0 CHECK (attempt BETWEEN 0 AND 4),
            lease_epoch        INTEGER NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
            claimant_id        TEXT CHECK (claimant_id IS NULL OR length(claimant_id) BETWEEN 1 AND 256),
            lease_expires_at   TEXT,
            error_code         TEXT CHECK (error_code IS NULL OR error_code IN (
                'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_LEASE_LOST',
                'BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT',
                'BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED',
                'BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED',
                'BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED'
            )),
            created_at         TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at         TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (tenant_id, source_id, source_revision_id, job_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            CHECK (
                (state IN ('claimed','publishing')
                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > 0)
                OR
                (state NOT IN ('leased','extracting','publishable')
                 AND claimant_id IS NULL AND lease_expires_at IS NULL)
            ),
            CHECK (state <> 'failed' OR error_code IS NOT NULL),
            UNIQUE (tenant_id, source_id, source_revision_id, extractor_id, snapshot_digest)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_graph_enrichment_jobs_claim ON graph_enrichment_jobs (tenant_id, state, lease_expires_at, created_at)",
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batches (
            batch_id           TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            job_id             TEXT NOT NULL,
            batch_digest       TEXT NOT NULL CHECK (length(batch_digest) = 64 AND batch_digest NOT GLOB '*[^0-9a-f]*'),
            canonical_bytes    BLOB NOT NULL,
            extractor_id       TEXT NOT NULL,
            created_at         TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_digest),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, source_id, source_revision_id, job_id)
                REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, job_id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_graph_enrichment_batches_source ON graph_enrichment_batches (tenant_id, source_id, source_revision_id)",
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_cells (
            tenant_id             TEXT NOT NULL,
            source_id             TEXT NOT NULL,
            source_revision_id    TEXT NOT NULL,
            batch_id              TEXT NOT NULL,
            source_local_node_key TEXT NOT NULL,
            cell_id               TEXT NOT NULL,
            content_hash          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key),
            UNIQUE (tenant_id, batch_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_edges (
            tenant_id             TEXT NOT NULL,
            source_id             TEXT NOT NULL,
            source_revision_id    TEXT NOT NULL,
            batch_id              TEXT NOT NULL,
            source_local_node_key TEXT NOT NULL,
            target_local_node_key TEXT NOT NULL,
            relation              TEXT NOT NULL,
            edge_id               TEXT NOT NULL,
            revision_id           TEXT NOT NULL,
            content_hash          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key, target_local_node_key, relation),
            UNIQUE (tenant_id, batch_id, edge_id, revision_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, edge_id, revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_heads (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            batch_id TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, source_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TRIGGER IF NOT EXISTS graph_enrichment_batches_no_update
        BEFORE UPDATE ON graph_enrichment_batches
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batches are immutable'); END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS graph_enrichment_batch_cells_no_update
        BEFORE UPDATE ON graph_enrichment_batch_cells
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batch mappings are immutable'); END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS graph_enrichment_batch_edges_no_update
        BEFORE UPDATE ON graph_enrichment_batch_edges
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batch mappings are immutable'); END
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_edges (
            tenant_id           TEXT NOT NULL,
            edge_id             TEXT NOT NULL,
            source_cell_id      TEXT NOT NULL,
            target_cell_id      TEXT NOT NULL,
            relation            TEXT NOT NULL,
            current_revision_id TEXT NOT NULL,
            created_at          TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, edge_id),
            UNIQUE (tenant_id, source_cell_id, target_cell_id, relation),
            FOREIGN KEY (tenant_id, edge_id, current_revision_id)
                REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_edges_source ON cell_edges (tenant_id, source_cell_id)",
        "CREATE INDEX IF NOT EXISTS idx_cell_edges_target ON cell_edges (tenant_id, target_cell_id)",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_commands (
            tenant_id               TEXT NOT NULL,
            command_id              TEXT NOT NULL,
            semantic_digest         TEXT NOT NULL,
            format_version          TEXT NOT NULL,
            canonical_payload_bytes BLOB NOT NULL,
            decision                TEXT NOT NULL CHECK (decision IN ('applied','rejected')),
            result_payload          TEXT NOT NULL,
            created_at              TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, command_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_aliases (
            tenant_id   TEXT NOT NULL,
            alias       TEXT NOT NULL,
            node_id     TEXT NOT NULL,
            source      TEXT NOT NULL,
            created_at  TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, alias),
            FOREIGN KEY (tenant_id, node_id) REFERENCES cells(tenant_id, id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_aliases_node_id ON cell_aliases (tenant_id, node_id)",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_ingestions (
            tenant_id       TEXT NOT NULL,
            ingestion_id    TEXT NOT NULL,
            manifest_digest TEXT NOT NULL,
        batch_kind      TEXT NOT NULL CHECK (batch_kind IN ('cell_edge_batch','portable')),
            decision        TEXT NOT NULL CHECK (decision IN ('applied','no_change')),
            result_payload  TEXT NOT NULL,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, ingestion_id)
        )
        """,
        # Execution Traces
        """
        CREATE TABLE IF NOT EXISTS execution_traces (
            id              TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            agent_id        TEXT NOT NULL,
            session_id      TEXT,
            user_id         TEXT,
            graph_name      TEXT,
            tool_calls      TEXT NOT NULL DEFAULT '[]',
            token_usage     TEXT NOT NULL DEFAULT '{}',
            timing_ms       INTEGER,
            security_flags  TEXT NOT NULL DEFAULT '{}',
            metadata        TEXT NOT NULL DEFAULT '{}',
            provenance      TEXT,
            created_at      TEXT DEFAULT (datetime('now')),
            graph_run_id    TEXT,
            payload_digest  TEXT,
            terminal_status TEXT CHECK (terminal_status IN ('succeeded','failed','cancelled')),
            terminal_reason TEXT,
            trace_schema_version TEXT NOT NULL DEFAULT 'legacy_v0',
            prompt_evidence TEXT NOT NULL DEFAULT '[]',
            steps           TEXT NOT NULL DEFAULT '[]',
            control_evidence TEXT NOT NULL DEFAULT '{}',
            final_verdict TEXT NOT NULL DEFAULT '{}'
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant ON execution_traces (tenant_id)",
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_session ON execution_traces (session_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_traces_run ON execution_traces (tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_traces_tenant_id_uq ON execution_traces (tenant_id, id)",
        """
        CREATE TABLE IF NOT EXISTS outcome_observations (
            observation_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            graph_run_id TEXT NOT NULL,
            verdict_digest TEXT NOT NULL,
            observation_kind TEXT NOT NULL CHECK (observation_kind IN ('verified_success','verified_failure','neutral')),
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            source_ref TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            canonical_digest TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            resolution_receipt TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CONSTRAINT outcome_observations_trace_scope_fk
                FOREIGN KEY (tenant_id, trace_id)
                REFERENCES execution_traces(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_outcome_observations_trace ON outcome_observations (tenant_id, trace_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_outcome_observations_tenant_id_uq ON outcome_observations (tenant_id, observation_id)",
        """
        CREATE TABLE IF NOT EXISTS outcome_synapse_effects (
            effect_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            observation_id TEXT NOT NULL,
            synapse_id TEXT NOT NULL,
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            idempotency_key TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CONSTRAINT outcome_synapse_effects_observation_scope_fk
                FOREIGN KEY (tenant_id, observation_id)
                REFERENCES outcome_observations(tenant_id, observation_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT outcome_synapse_effects_synapse_scope_fk
                FOREIGN KEY (tenant_id, synapse_id)
                REFERENCES synapses(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key, synapse_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_outcome_synapse_effects_observation ON outcome_synapse_effects (tenant_id, observation_id)",
        """
        CREATE TABLE IF NOT EXISTS execution_trace_artifacts (
            artifact_id         TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            project_id          TEXT NOT NULL,
            trace_id            TEXT NOT NULL,
            graph_run_id        TEXT NOT NULL,
            invocation_id       TEXT NOT NULL,
            provider_attempt_id TEXT NOT NULL,
            artifact_kind       TEXT NOT NULL CHECK (artifact_kind = 'model_io'),
            content_schema      TEXT NOT NULL CHECK (content_schema = 'contextunity.model-io-content/v1'),
            capture_state       TEXT NOT NULL CHECK (capture_state IN ('captured','disabled','redacted','rejected','unavailable')),
            storage_state       TEXT NOT NULL CHECK (storage_state IN ('hot','archiving','cold','restoring','purging','purged')),
            lifecycle_profile_id TEXT NOT NULL,
            content_digest      TEXT NOT NULL,
            reservation_digest  TEXT NOT NULL,
            protected_envelope  TEXT,
            archive_receipt     TEXT,
            request_bytes       INTEGER NOT NULL CHECK (request_bytes >= 0),
            response_bytes      INTEGER NOT NULL CHECK (response_bytes >= 0),
            revision            INTEGER NOT NULL CHECK (revision >= 1),
            created_at          TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
            purged_at           TEXT,
            UNIQUE (tenant_id, project_id, graph_run_id, provider_attempt_id, artifact_kind)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_trace_artifacts_trace ON execution_trace_artifacts (tenant_id, project_id, trace_id)",
        # UniversalDebugBus — negative-experience authority, separate from traces.
        """
        CREATE TABLE IF NOT EXISTS debug_cases (
            case_id             TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL CHECK (fingerprint_version = 'contextunity.udb-fingerprint/v1'),
            fingerprint         TEXT NOT NULL CHECK (length(fingerprint) = 64 AND fingerprint NOT GLOB '*[^0-9a-f]*'),
            fault_class         TEXT NOT NULL CHECK (fault_class IN ('agent_fault','infra_fault','upstream_fault','policy_fault','reference_fault')),
            operation_kind      TEXT NOT NULL CHECK (operation_kind IN ('brain_search','brain_read','auto_extract','secure_node','synapse_record','memory_synthesis','embedding_enrichment','model_invocation','tool_invocation','cell_edge_mutation')),
            policy_version      TEXT NOT NULL CHECK (policy_version = 'contextunity.error-evidence/v1'),
            comparison_key      TEXT NOT NULL,
            state               TEXT NOT NULL CHECK (state IN ('open','resolved')),
            fault_count         INTEGER NOT NULL CHECK (fault_count >= 1),
            success_count       INTEGER NOT NULL CHECK (success_count >= 0),
            q_error             REAL NOT NULL CHECK (q_error >= 0.0 AND q_error <= 1.0),
            case_revision       INTEGER NOT NULL CHECK (case_revision >= 1),
            first_occurred_at   TEXT NOT NULL,
            last_occurred_at    TEXT NOT NULL,
            resolved_at         TEXT,
            UNIQUE (tenant_id, case_id),
            UNIQUE (tenant_id, fingerprint_version, fingerprint)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_cases_tenant_state ON debug_cases (tenant_id, state, last_occurred_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS debug_case_occurrences (
            occurrence_id       TEXT PRIMARY KEY,
            case_id             TEXT NOT NULL,
            tenant_id           TEXT NOT NULL,
            producer_id         TEXT NOT NULL,
            idempotency_key     TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL,
            fingerprint         TEXT NOT NULL,
            fault_class         TEXT NOT NULL,
            operation_kind      TEXT NOT NULL,
            fault_code          TEXT NOT NULL,
            policy_version      TEXT NOT NULL,
            comparison_key      TEXT NOT NULL,
            trace_id            TEXT,
            graph_run_id        TEXT,
            node_id             TEXT,
            step_id             TEXT,
            occurred_at         TEXT NOT NULL,
            canonical_digest    TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, case_id, occurrence_id),
            UNIQUE (tenant_id, producer_id, idempotency_key)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_occurrences_case ON debug_case_occurrences (tenant_id, case_id, occurred_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS debug_case_recoveries (
            recovery_id            TEXT PRIMARY KEY,
            case_id                TEXT NOT NULL,
            tenant_id              TEXT NOT NULL,
            policy_version         TEXT NOT NULL,
            comparison_key         TEXT NOT NULL,
            expected_case_revision INTEGER NOT NULL,
            exposure_id            TEXT NOT NULL,
            kind                   TEXT NOT NULL CHECK (kind IN ('verified_recovery_probe','comparable_success')),
            verified_at            TEXT NOT NULL,
            canonical_digest       TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (case_id, exposure_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_recoveries_tenant_case ON debug_case_recoveries (tenant_id, case_id)",
        """
        CREATE TABLE IF NOT EXISTS debug_case_transitions (
            transition_id         TEXT PRIMARY KEY,
            case_id               TEXT NOT NULL,
            tenant_id             TEXT NOT NULL,
            transition_kind       TEXT NOT NULL CHECK (transition_kind IN ('resolved','reopened')),
            expected_case_revision INTEGER NOT NULL,
            trigger_occurrence_id TEXT,
            transitioned_at       TEXT NOT NULL,
            canonical_digest      TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, case_id, trigger_occurrence_id)
                REFERENCES debug_case_occurrences(tenant_id, case_id, occurrence_id) ON DELETE RESTRICT,
            UNIQUE (case_id, transition_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_transitions_tenant_case ON debug_case_transitions (tenant_id, case_id)",
        """
        CREATE TABLE IF NOT EXISTS debug_case_mitigations (
            attempt_id             TEXT PRIMARY KEY,
            case_id                TEXT NOT NULL,
            tenant_id              TEXT NOT NULL,
            expected_case_revision INTEGER NOT NULL,
            kind                   TEXT NOT NULL CHECK (kind IN ('retry','mitigation','manual_probe')),
            idempotency_key        TEXT NOT NULL,
            attempted_at           TEXT NOT NULL,
            canonical_digest        TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (case_id, idempotency_key)
        )
        """,
        # Conversation History
        """
        CREATE TABLE IF NOT EXISTS conversation_records (
            record_id        TEXT PRIMARY KEY,
            tenant_id        TEXT NOT NULL,
            user_id          TEXT NOT NULL,
            session_id       TEXT,
            role             TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool','legacy')),
            kind             TEXT NOT NULL CHECK (kind IN ('message','turn_summary','conversation_note','legacy_import')),
            content          TEXT NOT NULL,
            content_hash     TEXT NOT NULL CHECK (substr(content_hash, 1, 7) = 'sha256:' AND length(content_hash) = 71 AND substr(content_hash, 8) NOT GLOB '*[^0-9a-f]*'),
            source_hash      TEXT NOT NULL CHECK (substr(source_hash, 1, 7) = 'sha256:' AND length(source_hash) = 71 AND substr(source_hash, 8) NOT GLOB '*[^0-9a-f]*'),
            graph_run_id     TEXT,
            metadata_version INTEGER NOT NULL CHECK (metadata_version = 1),
            idempotency_key  TEXT NOT NULL,
            metadata         TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, idempotency_key)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_conversation_tenant_user_time ON conversation_records (tenant_id, user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_conversation_tenant_session_time ON conversation_records (tenant_id, session_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_conversation_tenant_run ON conversation_records (tenant_id, graph_run_id)",
        """
        CREATE TABLE IF NOT EXISTS conversation_migration_receipts (
            migration_id TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            source_count INTEGER NOT NULL,
            target_count INTEGER NOT NULL,
            source_digest TEXT NOT NULL,
            target_digest TEXT NOT NULL,
            completed_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (migration_id, tenant_id),
            CHECK (source_count = target_count),
            CHECK (source_digest = target_digest)
        )
        """,
        # BrainSynapse (Flat Memory Phase B) — mirrors the canonical Postgres
        # `synapses` table (postgres/schema.py `_synapses_schema`). SQLite
        # has no generated-column support in this SQLite build path, so
        # `q_composite` is stored (not generated) and kept in sync by the
        # storage mixin at write/update time using the same formula.
        """
        CREATE TABLE IF NOT EXISTS synapses (
            id                  TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            agent_id            TEXT NOT NULL,
            graph_name          TEXT,
            graph_run_id        TEXT,
            node_id             TEXT,
            node_name           TEXT,
            action_type         TEXT NOT NULL,
            action_data         TEXT NOT NULL,
            action_data_ref     TEXT,
            context_summary     TEXT,
            thought_trace_ref   TEXT,
            content_hash        TEXT,
            client_id           TEXT,
            node_role           TEXT NOT NULL DEFAULT 'worker',
            fault_class         TEXT,
            status              TEXT NOT NULL DEFAULT 'active',
            q_action            REAL NOT NULL DEFAULT 0.5,
            q_hypothesis        REAL NOT NULL DEFAULT 0.5,
            q_relevance         REAL NOT NULL DEFAULT 0.5,
            q_composite         REAL NOT NULL DEFAULT 0.5,
            scope_path          TEXT,
            metadata            TEXT NOT NULL DEFAULT '{}',
            created_at          TEXT DEFAULT (datetime('now')),
            updated_at          TEXT DEFAULT (datetime('now'))
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_synapses_tenant ON synapses (tenant_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_synapses_tenant_id_uq ON synapses (tenant_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_agent ON synapses (tenant_id, agent_id)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_run ON synapses (graph_run_id)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_q_composite ON synapses (q_composite DESC)",
        # Ranked-lookup index: query_synapses scopes by tenant then orders by
        # q_composite DESC — tenant-leading composite avoids scanning other
        # tenants' rows (parity with Postgres synapses_tenant_q_composite_idx).
        "CREATE INDEX IF NOT EXISTS idx_synapses_tenant_q_composite ON synapses (tenant_id, q_composite DESC)",
    ]


def build_vector_ddl(vector_dim: int) -> list[str]:
    """Virtual table DDL for sqlite-vec (requires extension)."""
    return [
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS vec_cells USING vec0(
            node_id TEXT PRIMARY KEY,
            embedding float[{vector_dim}]
        )
        """,
    ]


__all__ = [
    "SCHEMA_VERSION",
    "apply_documentation_cell_kind_migration",
    "apply_documentation_visibility_migration",
    "apply_preflight_renames",
    "apply_udb_digest_upgrade",
    "build_core_ddl",
    "build_vector_ddl",
    "ensure_cell_kind_guards",
    "ensure_cell_source_lifecycle_cells",
    "ensure_cell_visibility_guards",
    "ensure_source_type_guards",
    "reject_legacy_documentation_for_clean_start",
]

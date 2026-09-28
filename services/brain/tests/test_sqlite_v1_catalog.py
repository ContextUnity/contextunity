"""Public SQLite v1 catalog validation and no-write behavior."""

from __future__ import annotations

import sqlite3
from hashlib import sha256
from pathlib import Path

import pytest

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.sqlite._schema_catalog_validation import (
    sqlite_v1_catalog_is_canonical,
    sqlite_v1_pre_consolidation_catalog_is_canonical,
    sqlite_v1_pre_retirement_catalog_is_canonical,
    sqlite_v1_pre_trace_catalog_is_canonical,
)
from contextunity.brain.storage.sqlite._schema_core_catalog import core_catalog_statements
from contextunity.brain.storage.sqlite._schema_engrams import engram_catalog_statements
from contextunity.brain.storage.sqlite._schema_graph_enrichment import (
    graph_enrichment_statements,
    pre_consolidation_graph_enrichment_statements,
    pre_trace_v1_graph_enrichment_statements,
)
from contextunity.brain.storage.sqlite._schema_runtime_catalog import runtime_catalog_statements
from contextunity.brain.storage.sqlite.store import SqliteBrainStore

# Freezes the typed-owner catalog before the current traversal index.
_PRE_TRAVERSAL_CURRENT_CATALOG_SHA256 = (
    "793074e9202d563d501c8843b4877f9d21ca21a91feda8f6874d1b343d85084e"
)
_RETIRED_CONSOLIDATION_STATEMENTS = (
    """
    CREATE TABLE consolidation_runs (
        run_id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        owner_user_id TEXT NOT NULL,
        project_id TEXT NOT NULL,
        operation_id TEXT NOT NULL,
        request_digest TEXT NOT NULL CHECK (length(request_digest) = 64),
        status TEXT NOT NULL CHECK (status IN (
            'gate_off','planned','dispatch_pending','running','no_change',
            'review_required','failed','committed','projection_failed'
        )),
        request_json TEXT NOT NULL,
        run_json TEXT NOT NULL,
        dispatch_claim_id TEXT,
        dispatch_claim_expires_at INTEGER,
        UNIQUE (tenant_id, owner_user_id, project_id, operation_id),
        CONSTRAINT consolidation_runs_snapshot_parent_identity_key UNIQUE (
            run_id, tenant_id, owner_user_id, project_id, request_digest
        )
    )
    """,
    "CREATE INDEX idx_consolidation_runs_owner ON consolidation_runs "
    "(tenant_id, owner_user_id, project_id, run_id)",
    """
    CREATE TABLE consolidation_evidence_snapshots (
        run_id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        owner_user_id TEXT NOT NULL,
        project_id TEXT NOT NULL,
        request_digest TEXT NOT NULL CHECK (length(request_digest) = 64),
        snapshot_id TEXT NOT NULL UNIQUE,
        snapshot_json TEXT NOT NULL CHECK (json_valid(snapshot_json) AND json_type(snapshot_json) = 'object'),
        FOREIGN KEY (
            run_id, tenant_id, owner_user_id, project_id, request_digest
        ) REFERENCES consolidation_runs (
            run_id, tenant_id, owner_user_id, project_id, request_digest
        ) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX idx_consolidation_snapshots_owner ON consolidation_evidence_snapshots "
    "(tenant_id, owner_user_id, project_id, run_id)",
    """
    CREATE TRIGGER consolidation_evidence_snapshots_no_update
    BEFORE UPDATE ON consolidation_evidence_snapshots
    BEGIN
        SELECT RAISE(ABORT, 'consolidation evidence snapshots are append-only');
    END
    """,
    """
    CREATE TRIGGER consolidation_evidence_snapshots_no_delete
    BEFORE DELETE ON consolidation_evidence_snapshots
    BEGIN
        SELECT RAISE(ABORT, 'consolidation evidence snapshots are append-only');
    END
    """,
)


def _database_snapshot(store: SqliteBrainStore) -> str:
    with store.get_sqlite_connection() as db:
        return "\n".join(db.iterdump())


def _database_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _database_dump(path: Path) -> str:
    with sqlite3.connect(path) as db:
        return "\n".join(db.iterdump())


def _create_predecessor_catalog(path: Path, *, pre_trace: bool) -> None:
    """Install an exact historical catalog in the test database without runtime helpers."""
    graph_statements = (
        pre_trace_v1_graph_enrichment_statements()
        if pre_trace
        else pre_consolidation_graph_enrichment_statements()
    )
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        for statement in (
            core_catalog_statements()
            + graph_statements
            + runtime_catalog_statements()
            + engram_catalog_statements()
            + (_RETIRED_CONSOLIDATION_STATEMENTS if pre_trace else ())
        ):
            db.execute(statement)
        db.executemany(
            "INSERT INTO schema_meta(key,value) VALUES (?,?)",
            (
                ("schema_version", "20"),
                ("canonical_document_clean_start", "v1"),
                ("brain_schema_baseline", "v1"),
            ),
        )


def _add_retired_tables(path: Path) -> None:
    """Add the exact historic CU-384 DDL to an otherwise current catalog."""
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        for statement in _RETIRED_CONSOLIDATION_STATEMENTS:
            db.execute(statement)


def _assert_no_retired_tables(db: sqlite3.Connection) -> None:
    tables = {
        str(row[0]) for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "consolidation_runs" not in tables
    assert "consolidation_evidence_snapshots" not in tables


def _durable_catalog(path: Path) -> tuple[tuple[str, str, str], ...]:
    with sqlite3.connect(path) as db:
        return tuple(
            (str(kind), str(name), str(sql))
            for kind, name, sql in db.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL "
                "AND type IN ('table', 'index', 'trigger', 'view') ORDER BY type, name"
            )
        )


@pytest.mark.asyncio
async def test_dropping_current_traversal_index_restores_previous_catalog(
    tmp_path: Path,
) -> None:
    path = tmp_path / "current.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="cell-a",
        cell_kind="concept",
        content="content",
        source_type="test",
        scope_path="tenant",
    )
    with store.get_sqlite_connection() as db:
        metadata = tuple(
            tuple(row) for row in db.execute("SELECT key, value FROM schema_meta ORDER BY key")
        )
        rows = tuple(tuple(row) for row in db.execute("SELECT * FROM cells ORDER BY tenant_id, id"))
    current = _durable_catalog(path)
    with sqlite3.connect(path) as db:
        db.execute("DROP INDEX idx_cell_edges_tenant_relation_edge_source")
    previous = _durable_catalog(path)
    assert sha256(repr(previous).encode()).hexdigest() == _PRE_TRAVERSAL_CURRENT_CATALOG_SHA256
    assert previous == tuple(
        row for row in current if row[1] != "idx_cell_edges_tenant_relation_edge_source"
    )
    with sqlite3.connect(path) as db:
        assert (
            tuple(
                tuple(row) for row in db.execute("SELECT key, value FROM schema_meta ORDER BY key")
            )
            == metadata
        )
        assert (
            tuple(tuple(row) for row in db.execute("SELECT * FROM cells ORDER BY tenant_id, id"))
            == rows
        )
    assert all(
        "idx_cell_edges_tenant_relation_edge_source" not in statement
        for statement in pre_consolidation_graph_enrichment_statements()
    )
    assert any(
        "idx_cell_edges_tenant_relation_edge_source" in statement
        for statement in graph_enrichment_statements()
    )


@pytest.mark.parametrize(
    "mutation",
    (
        "DROP TRIGGER graph_enrichment_batches_no_update",
        "CREATE TABLE unexpected_brain_table (id INTEGER)",
        "CREATE INDEX unexpected_brain_index ON cells (tenant_id)",
        "CREATE TRIGGER unexpected_brain_trigger AFTER INSERT ON cells BEGIN SELECT 1; END",
        "CREATE VIEW unexpected_brain_view AS SELECT 1 AS id",
    ),
)
def test_sqlite_store_rejects_mutated_catalog_without_write(tmp_path: Path, mutation: str) -> None:
    path = tmp_path / "mutated.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with sqlite3.connect(path) as db:
        db.execute(mutation)
    before = _database_snapshot(store)
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert _database_snapshot(store) == before


def test_sqlite_store_rejects_traversal_repair_when_catalog_is_otherwise_corrupt(
    tmp_path: Path,
) -> None:
    """Traversal-index repair must not accept unrelated catalog corruption."""
    path = tmp_path / "traversal-repair-corrupt.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with store.get_sqlite_connection() as db:
        db.execute("DROP INDEX idx_cell_edges_source_relation_edge")
        db.execute("CREATE TABLE unexpected_brain_table (id INTEGER)")
    before = _database_snapshot(store)

    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert _database_snapshot(store) == before


def test_sqlite_store_rejects_quoted_trigger_message_mutation_without_write(tmp_path: Path) -> None:
    path = tmp_path / "quoted-trigger-message.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with store.get_sqlite_connection() as db:
        db.execute("PRAGMA writable_schema = ON")
        try:
            updated = db.execute(
                "UPDATE sqlite_master SET sql = replace(sql, ?, ?) "
                "WHERE type = 'trigger' AND name = 'cell_source_revisions_no_update'",
                (
                    "accepted source revisions are immutable",
                    "accepted  source revisions are immutable",
                ),
            )
            assert updated.rowcount == 1
        finally:
            db.execute("PRAGMA writable_schema = OFF")
    before = _database_snapshot(store)
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert _database_snapshot(store) == before


@pytest.mark.skipif(
    not SqliteBrainStore.has_sqlite_vec(), reason="sqlite-vec extension is not installed"
)
def test_sqlite_vec_virtual_table_and_owned_shadows_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "sqlite-vec.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with store.get_sqlite_connection() as db:
        objects = {
            str(name)
            for name, _ in db.execute(
                "SELECT name, sql FROM sqlite_master "
                "WHERE name = 'vec_cells' OR name LIKE 'vec_cells_%'"
            )
        }
    assert objects == {
        "vec_cells",
        "vec_cells_chunks",
        "vec_cells_info",
        "vec_cells_rowids",
        "vec_cells_vector_chunks00",
    }
    before = _database_snapshot(store)
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=9)
    assert _database_snapshot(store) == before
    SqliteBrainStore(db_path=str(path), vector_dim=8)


def test_sqlite_store_reopens_clean_existing_catalog_without_vector_objects(tmp_path: Path) -> None:
    path = tmp_path / "no-vector.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with store.get_sqlite_connection() as db:
        db.execute("DROP TABLE IF EXISTS vec_cells")
    before = _database_bytes(path)
    SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert _database_bytes(path) == before


@pytest.mark.skipif(
    not SqliteBrainStore.has_sqlite_vec(), reason="sqlite-vec extension is not installed"
)
@pytest.mark.parametrize(
    "mutation",
    ("CREATE TABLE vec_cells_extra (id TEXT PRIMARY KEY)", "DROP TABLE vec_cells_info"),
)
def test_sqlite_store_rejects_invalid_vector_catalog_without_write(
    tmp_path: Path, mutation: str
) -> None:
    path = tmp_path / "invalid-vector.sqlite3"
    SqliteBrainStore(db_path=str(path), vector_dim=8)
    with sqlite3.connect(path) as db:
        db.execute(mutation)
    before = _database_bytes(path)
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert _database_bytes(path) == before


def test_sqlite_store_creates_and_records_clean_v1_baseline(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    with store.get_sqlite_connection() as db:
        assert (
            db.execute(
                "SELECT value FROM schema_meta WHERE key = 'brain_schema_baseline'"
            ).fetchone()[0]
            == "v1"
        )
        assert (
            db.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()[0]
            == "21"
        )
        _assert_no_retired_tables(db)


def test_exact_pre_consolidation_catalog_upgrades_to_current_without_retired_tables(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pre-consolidation.sqlite3"
    _create_predecessor_catalog(path, pre_trace=False)
    with sqlite3.connect(path) as db:
        assert sqlite_v1_pre_consolidation_catalog_is_canonical(db, vector_dim=8)

    store = SqliteBrainStore(db_path=str(path), vector_dim=8)

    with store.get_sqlite_connection() as db:
        assert sqlite_v1_catalog_is_canonical(db, vector_dim=8)
        _assert_no_retired_tables(db)


def test_exact_pre_trace_catalog_converts_trace_and_retires_old_tables_atomically(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pre-trace.sqlite3"
    _create_predecessor_catalog(path, pre_trace=True)
    with sqlite3.connect(path) as db:
        assert sqlite_v1_pre_trace_catalog_is_canonical(db, vector_dim=8)

    store = SqliteBrainStore(db_path=str(path), vector_dim=8)

    with store.get_sqlite_connection() as db:
        assert sqlite_v1_catalog_is_canonical(db, vector_dim=8)
        _assert_no_retired_tables(db)
        trace_sql = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='execution_traces'"
        ).fetchone()[0]
        assert "contextunity.execution-trace/v1" in trace_sql


def test_exact_pre_retirement_catalog_drops_retired_tables_and_preserves_cells(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pre-retirement.sqlite3"
    SqliteBrainStore(db_path=str(path), vector_dim=8)
    _add_retired_tables(path)
    with sqlite3.connect(path) as db:
        assert sqlite_v1_pre_retirement_catalog_is_canonical(db, vector_dim=8)

    upgraded = SqliteBrainStore(db_path=str(path), vector_dim=8)

    with upgraded.get_sqlite_connection() as db:
        assert sqlite_v1_catalog_is_canonical(db, vector_dim=8)
        _assert_no_retired_tables(db)


def test_malformed_retirement_predecessor_fails_without_partial_mutation(tmp_path: Path) -> None:
    path = tmp_path / "malformed-retirement.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    _add_retired_tables(path)
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE consolidation_runs ADD COLUMN unexpected TEXT")
    before = _database_snapshot(store)

    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert _database_snapshot(store) == before


@pytest.mark.asyncio
async def test_late_retirement_upgrade_failure_rolls_back_table_drops(tmp_path: Path) -> None:
    path = tmp_path / "retirement-rollback.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="cell-a",
        cell_kind="concept",
        content="content",
        source_type="test",
        scope_path="tenant",
    )
    _add_retired_tables(path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE cells SET content_hash='invalid' WHERE id='cell-a'")
    before = _database_snapshot(store)

    with pytest.raises(BrainCellDataContractError, match="content_hash"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert _database_snapshot(store) == before
    with sqlite3.connect(path) as db:
        tables = {
            str(row[0]) for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "consolidation_runs" in tables
        assert "consolidation_evidence_snapshots" in tables
        assert db.execute("SELECT content_hash FROM cells WHERE id='cell-a'").fetchone() == (
            "invalid",
        )


def test_sqlite_store_rejects_nonbaseline_database(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE legacy_brain_state (id INTEGER)")
    before = _database_dump(path)
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert _database_dump(path) == before

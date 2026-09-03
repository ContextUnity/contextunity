"""Public SQLite v1 catalog validation and no-write behavior."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from contextunity.brain.storage.sqlite.store import SqliteBrainStore


def _database_snapshot(store: SqliteBrainStore) -> str:
    with store.get_sqlite_connection() as db:
        return "\n".join(db.iterdump())


def _database_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _database_dump(path: Path) -> str:
    with sqlite3.connect(path) as db:
        return "\n".join(db.iterdump())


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


def test_sqlite_store_rejects_nonbaseline_database(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE legacy_brain_state (id INTEGER)")
    before = _database_dump(path)
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert _database_dump(path) == before

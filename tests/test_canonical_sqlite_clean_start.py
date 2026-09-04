"""Public SQLite clean-start storage seam."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.brain.storage.sqlite import SqliteBrainStore

type CatalogMutation = Callable[[Path], SqliteBrainStore]


def _quoted_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _database_snapshot(database: Path | SqliteBrainStore) -> tuple[object, ...]:
    if isinstance(database, Path):
        connection_factory = sqlite3.connect(str(database))
    else:
        connection_factory = database.get_sqlite_connection()
    with connection_factory as connection:
        objects = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        ).fetchall()
        meta = (
            connection.execute("SELECT key, value FROM schema_meta ORDER BY key").fetchall()
            if any(row[1] == "schema_meta" for row in objects)
            else ()
        )
        tables = tuple(
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name != 'schema_meta' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            ).fetchall()
        )
        rows = tuple(
            (table, connection.execute(f"SELECT * FROM {_quoted_identifier(table)}").fetchall()) for table in tables
        )
    return objects, meta, rows


def _seed_application_cell(path: Path, *, tenant_id: str = "tenant-a") -> SqliteBrainStore:
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    asyncio.run(
        store.upsert_cell(
            tenant_id=tenant_id,
            cell_kind="document",
            content="seeded application cell",
            source_type="manual",
        )
    )
    return store


def _malformed_canonical_marker(path: Path) -> SqliteBrainStore:
    store = _seed_application_cell(path)
    with store.get_sqlite_connection() as connection:
        connection.execute("UPDATE schema_meta SET value = 'v0' WHERE key = 'brain_schema_baseline'")
    return store


def _incomplete_lifecycle_contract(path: Path) -> SqliteBrainStore:
    store = _seed_application_cell(path)
    with store.get_sqlite_connection() as connection:
        connection.execute("DROP TRIGGER cells_source_managed_immutable_guard")
    return store


def _wrong_required_index(path: Path) -> SqliteBrainStore:
    store = _seed_application_cell(path)
    with store.get_sqlite_connection() as connection:
        connection.execute("DROP INDEX idx_cell_sources_lookup")
    return store


def _reserved_lifecycle_object(path: Path) -> SqliteBrainStore:
    store = _seed_application_cell(path)
    with store.get_sqlite_connection() as connection:
        connection.execute("DROP TABLE cell_sources")
        connection.execute("CREATE VIEW cell_sources AS SELECT 1 AS id")
    return store


def _legacy_documentation_inventory(path: Path) -> SqliteBrainStore:
    store = _seed_application_cell(path, tenant_id="_doc")
    with store.get_sqlite_connection() as connection:
        connection.execute("DELETE FROM schema_meta WHERE key = 'canonical_document_clean_start'")
    return store


@pytest.mark.parametrize(
    ("mutate", "error"),
    [
        pytest.param(
            _malformed_canonical_marker,
            "requires the v1 baseline",
            id="malformed-canonical-marker",
        ),
        pytest.param(
            _incomplete_lifecycle_contract,
            "complete v1 catalog",
            id="incomplete-lifecycle-contract",
        ),
        pytest.param(
            _wrong_required_index,
            "complete v1 catalog",
            id="wrong-required-index",
        ),
        pytest.param(
            _reserved_lifecycle_object,
            "complete v1 catalog",
            id="reserved-lifecycle-object",
        ),
        pytest.param(
            _legacy_documentation_inventory,
            "legacy documentation",
            id="legacy-documentation-inventory",
        ),
    ],
)
def test_sqlite_clean_start_rejects_invalid_catalog_without_mutation(
    tmp_path: Path,
    mutate: CatalogMutation,
    error: str,
) -> None:
    path = tmp_path / "invalid-catalog.sqlite3"
    store = mutate(path)
    before = _database_snapshot(store)

    with pytest.raises(sqlite3.IntegrityError, match=error):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert _database_snapshot(store) == before


def test_sqlite_clean_start_rejects_legacy_cells_with_dependent_rows_without_mutation(
    tmp_path: Path,
) -> None:
    """A legacy upgrade-shaped catalog is rejected before its durable references change."""
    path = tmp_path / "legacy-cells.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(
            """
            CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO schema_meta (key, value) VALUES ('schema_version', '15');
            CREATE TABLE cells (id TEXT PRIMARY KEY);
            INSERT INTO cells (id) VALUES ('legacy-cell');
            CREATE TABLE durable_cell_references (
                reference_id TEXT PRIMARY KEY,
                cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE
            );
            CREATE TABLE restrictive_cell_references (
                reference_id TEXT PRIMARY KEY,
                cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE RESTRICT
            );
            INSERT INTO durable_cell_references (reference_id, cell_id)
                VALUES ('cascade-reference', 'legacy-cell');
            INSERT INTO restrictive_cell_references (reference_id, cell_id)
                VALUES ('restrict-reference', 'legacy-cell');
            """
        )
    before = _database_snapshot(path)

    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert _database_snapshot(path) == before


def test_sqlite_clean_start_bootstraps_catalog_and_preserves_tenant_authority(
    tmp_path: Path,
) -> None:
    path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)

    created = asyncio.run(
        store.upsert_cell(
            tenant_id="tenant-a",
            cell_kind="document",
            content="clean-start document",
            source_type="manual",
        )
    )
    assert created["tenant_id"] == "tenant-a"
    assert asyncio.run(store.query_cells(tenant_id="tenant-b")) == []
    assert len(asyncio.run(store.query_cells(tenant_id="tenant-a"))) == 1

    with store.get_sqlite_connection() as connection:
        assert dict(
            connection.execute(
                "SELECT key, value FROM schema_meta "
                "WHERE key IN ('brain_schema_baseline', 'canonical_document_clean_start')"
            )
        ) == {
            "brain_schema_baseline": "v1",
            "canonical_document_clean_start": "v1",
        }

    restarted = SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert [row["id"] for row in asyncio.run(restarted.query_cells(tenant_id="tenant-a"))] == [created["id"]]

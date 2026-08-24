"""Tests for the unreleased single-revision Brain v1 baseline."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import pkgutil
import sqlite3
import sys
import types
from pathlib import Path

import pytest

from contextunity.brain.storage.postgres import schema as postgres_schema
from contextunity.brain.storage.sqlite import schema as sqlite_schema
from contextunity.brain.storage.sqlite._schema_source_lifecycle import (
    ensure_cell_source_lifecycle_cells as owner_ensure_cell_source_lifecycle_cells,
)
from contextunity.brain.storage.sqlite._schema_source_lifecycle import (
    reject_legacy_documentation_for_clean_start as owner_reject_legacy_documentation_for_clean_start,
)
from contextunity.brain.storage.sqlite.store import SqliteBrainStore

_VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
_BASELINE = _VERSIONS / "0001_brain_v1_baseline.py"


def _baseline_statements(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CATALOG_ARTIFACT

    statements: list[str] = []
    snapshot = json.dumps(CATALOG_ARTIFACT.catalog)

    def _execute(_: object) -> object:
        return types.SimpleNamespace(scalar_one=lambda: snapshot)

    fake_alembic = types.ModuleType("alembic")
    fake_alembic.__dict__["op"] = types.SimpleNamespace(
        execute=statements.append,
        get_bind=lambda: types.SimpleNamespace(execute=_execute),
    )
    monkeypatch.setitem(sys.modules, "alembic", fake_alembic)
    spec = importlib.util.spec_from_file_location("_brain_v1_baseline", _BASELINE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.upgrade()
    assert not hasattr(module, "downgrade")
    return statements


def test_baseline_is_the_only_discoverable_revision() -> None:
    assert [path.name for path in _VERSIONS.glob("*.py")] == ["0001_brain_v1_baseline.py"]


def test_baseline_migration_equals_current_postgres_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    statements = _baseline_statements(monkeypatch)
    expected = [
        *postgres_schema.build_extension_sql(),
        *postgres_schema.build_schema_sql(vector_dim=768),
        *postgres_schema.build_rls_sql(),
    ]
    assert statements == expected


def test_baseline_calls_the_shared_read_only_catalog_validator() -> None:
    source = _BASELINE.read_text(encoding="utf-8")

    assert "catalog_validation_query(vector_dimension=vector_dim)" in source
    assert "validate_catalog_snapshot(snapshot, vector_dimension=vector_dim)" in source
    assert "build_graph_enrichment" not in source


def test_baseline_installs_and_validates_the_complete_cells_policy_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    statements = _baseline_statements(monkeypatch)
    installed = "\n".join(statements)
    for policy in (
        "cells_tenant_isolation_select",
        "cells_source_purge_select",
        "cells_tenant_isolation_insert",
        "cells_tenant_isolation_update",
        "cells_tenant_isolation_delete",
    ):
        assert f"CREATE POLICY {policy} ON cells" in installed
    for policy in (
        "cell_sources_tenant_isolation_select",
        "cell_source_revisions_tenant_isolation_select",
        "cell_source_revision_cells_tenant_isolation_select",
    ):
        assert f"CREATE POLICY {policy}" in installed
    for table in ("cell_source_revisions", "cell_source_revision_cells"):
        assert f"GRANT DELETE, INSERT, SELECT ON {table} TO brain_app;" in installed
        assert f"GRANT SELECT ON {table} TO brain_admin;" in installed
    assert "GRANT SELECT ON cell_sources TO brain_admin;" in installed
    assert "GRANT INSERT, SELECT ON cell_sources TO brain_app;" in installed
    assert "GRANT UPDATE (" in installed
    assert all("catalog_validation_query" not in statement for statement in statements)


def test_baseline_creates_complete_cells_before_rls(monkeypatch: pytest.MonkeyPatch) -> None:
    statements = _baseline_statements(monkeypatch)
    cells_index, cells_ddl = next(
        (index, statement)
        for index, statement in enumerate(statements)
        if "CREATE TABLE IF NOT EXISTS cells" in statement
    )
    rls_index = next(
        index
        for index, statement in enumerate(statements)
        if "ALTER TABLE IF EXISTS cells ENABLE ROW LEVEL SECURITY" in statement
    )

    assert cells_index < rls_index
    for definition in (
        "content_hash    TEXT NOT NULL",
        "confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "visibility      TEXT NOT NULL DEFAULT 'tenant'",
        "CHECK (visibility IN ('private', 'tenant', 'public'))",
        "updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
    ):
        assert definition in cells_ddl
    assert not any("ALTER TABLE cells ADD COLUMN" in statement for statement in statements)


def test_schema_modules_import_without_deleted_implementation() -> None:
    for package_name in (
        "contextunity.brain.storage.sqlite",
        "contextunity.brain.storage.postgres",
    ):
        package = importlib.import_module(package_name)
        for module in pkgutil.iter_modules(package.__path__, f"{package_name}."):
            if module.name.rsplit(".", 1)[-1].startswith("_schema") or module.name.endswith(
                ".schema"
            ):
                importlib.import_module(module.name)


def test_sqlite_source_lifecycle_facade_has_a_v1_only_owner() -> None:
    assert (
        sqlite_schema.ensure_cell_source_lifecycle_cells is owner_ensure_cell_source_lifecycle_cells
    )
    assert (
        sqlite_schema.reject_legacy_documentation_for_clean_start
        is owner_reject_legacy_documentation_for_clean_start
    )
    import sqlite3

    with sqlite3.connect(":memory:") as db:
        for statement in sqlite_schema.build_core_ddl():
            db.execute(statement)
        sqlite_schema.ensure_cell_source_lifecycle_cells(db)
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE cells (id TEXT PRIMARY KEY)")
        with pytest.raises(sqlite3.IntegrityError, match="v1 source lifecycle baseline"):
            sqlite_schema.ensure_cell_source_lifecycle_cells(db)


def test_sqlite_marked_v1_catalog_rejection_does_not_write(tmp_path: Path) -> None:
    path = tmp_path / "marked.sqlite3"
    with sqlite3.connect(path) as db:
        for statement in sqlite_schema.build_core_ddl():
            db.execute(statement)
        db.execute("DROP TRIGGER graph_enrichment_batches_no_update")
        before = "\n".join(db.iterdump())
        with pytest.raises(sqlite3.IntegrityError, match="v1 graph-enrichment guards"):
            sqlite_schema.ensure_cell_source_lifecycle_cells(db)
        assert "\n".join(db.iterdump()) == before


@pytest.mark.parametrize(
    "extra",
    (
        "CREATE TABLE unexpected_brain_table (id INTEGER)",
        "CREATE INDEX unexpected_brain_index ON cells (tenant_id)",
        "CREATE TRIGGER unexpected_brain_trigger AFTER INSERT ON cells BEGIN SELECT 1; END",
        "CREATE VIEW unexpected_brain_view AS SELECT 1 AS id",
    ),
)
def test_sqlite_marked_v1_arbitrary_catalog_rejection_does_not_write(
    tmp_path: Path, extra: str
) -> None:
    path = tmp_path / "marked-view.sqlite3"
    with sqlite3.connect(path) as db:
        for statement in sqlite_schema.build_core_ddl():
            db.execute(statement)
        db.execute(extra)
        before = "\n".join(db.iterdump())
        with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
            sqlite_schema.ensure_cell_source_lifecycle_cells(db)
        assert "\n".join(db.iterdump()) == before


def test_sqlite_wrong_kind_for_vec_cells_rejects_without_write(tmp_path: Path) -> None:
    path = tmp_path / "wrong-vec-kind.sqlite3"
    with sqlite3.connect(path) as db:
        for statement in sqlite_schema.build_core_ddl():
            db.execute(statement)
        db.execute("CREATE TABLE vec_cells (node_id TEXT PRIMARY KEY)")
        before = "\n".join(db.iterdump())
        with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
            sqlite_schema.ensure_cell_source_lifecycle_cells(db)
        assert "\n".join(db.iterdump()) == before


@pytest.mark.skipif(
    not SqliteBrainStore.has_sqlite_vec(),
    reason="sqlite-vec extension is not installed",
)
def test_sqlite_vec_virtual_table_and_owned_shadows_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "sqlite-vec.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with store.get_sqlite_connection() as db:
        kinds = {
            str(name): str(kind)
            for name, kind in db.execute(
                "SELECT name, type FROM pragma_table_list WHERE schema = 'main'"
            )
        }
        assert kinds["vec_cells"] == "virtual"
        assert any(
            kind == "shadow" and name.startswith("vec_cells_") for name, kind in kinds.items()
        )

    asyncio.run(store.close())

    reopened = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with reopened.get_sqlite_connection() as db:
        db.execute("CREATE TABLE arbitrary_durable_object (id INTEGER)")
    with pytest.raises(sqlite3.IntegrityError, match="complete v1 catalog"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)


def test_schema_owner_modules_stay_within_400_lines() -> None:
    storage = Path(__file__).resolve().parents[2] / "src/contextunity/brain/storage"
    paths = [
        path
        for backend in ("sqlite", "postgres")
        for path in (storage / backend).glob("_schema*.py")
    ]
    paths.extend(storage / backend / "schema.py" for backend in ("sqlite", "postgres"))

    assert all(
        len(path.read_text(encoding="utf-8").splitlines()) <= 400
        and max(map(len, path.read_text(encoding="utf-8").splitlines()), default=0) <= 120
        for path in paths
    )


def test_baseline_contains_no_compatibility_path() -> None:
    source = _BASELINE.read_text(encoding="utf-8").lower()
    for forbidden in ("legacy", "backfill", "bootstrap", "preflight", "allow_"):
        assert forbidden not in source


def test_sqlite_store_creates_and_records_clean_v1_baseline(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    with store._get_connection() as db:
        assert (
            db.execute(
                "SELECT value FROM schema_meta WHERE key = 'brain_schema_baseline'"
            ).fetchone()[0]
            == "v1"
        )


def test_sqlite_store_rejects_nonbaseline_database(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite3"
    import sqlite3

    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE legacy_brain_state (id INTEGER)")
    with pytest.raises(sqlite3.IntegrityError, match="requires the v1 baseline"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

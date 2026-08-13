"""Terminal CU-489 migration proof for forbidden graph-delivery schema."""

from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "versions"
    / "0034_document_graph_strict_fail_closed.py"
)


def _migration_sql() -> str:
    return _MIGRATION_PATH.read_text(encoding="utf-8")


def _migration_operation_sql(filename: str, *, downgrade: bool = False) -> str:
    """Load one Alembic operation and capture its executable SQL."""
    path = _MIGRATION_PATH.parent / filename
    statements: list[str] = []
    fake_alembic = types.ModuleType("alembic")
    setattr(fake_alembic, "op", types.SimpleNamespace(execute=statements.append))
    real_alembic = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    try:
        spec = importlib.util.spec_from_file_location(f"_{path.stem}_under_test", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if downgrade:
            module.downgrade()
        else:
            module.upgrade()
    finally:
        if real_alembic is None:
            del sys.modules["alembic"]
        else:
            sys.modules["alembic"] = real_alembic
    assert len(statements) == 1
    return statements[0]


def test_terminal_migration_removes_every_legacy_model_policy_schema_surface() -> None:
    """0034 must clean historical policy artifacts, not only table columns."""
    sql = _migration_sql()

    for removal in (
        "DROP COLUMN model_profile_id",
        "DROP COLUMN policy_digest",
        "DROP INDEX IF EXISTS",
        "DROP POLICY IF EXISTS",
        "DROP TRIGGER IF EXISTS",
        "DROP FUNCTION IF EXISTS",
        "REVOKE ALL",
    ):
        assert removal in sql


def test_terminal_migration_installs_only_the_final_snapshot_replacement() -> None:
    """The final job identity is snapshot-bound and downgrade remains closed."""
    sql = _migration_sql()

    assert 'down_revision = "0033_graph_enrichment_batches"' in sql
    assert "snapshot_digest TEXT NOT NULL" in sql
    assert "graph_enrichment_jobs_semantic_identity_key UNIQUE" in sql
    assert "state IN ('queued','claimed','publishing','published','skipped','failed')" in sql
    assert "cannot downgrade strict document graph schema" in sql


@pytest.mark.integration_live
def test_live_historical_error_code_constraint_is_replaced_by_0034() -> None:
    """0034 upgrades the 0032 constraint name collision to the strict final check."""
    dsn = (os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if not dsn:
        pytest.skip("BRAIN_TEST_DSN not set")
    if dsn.startswith("postgresql://"):
        dsn = dsn.replace("postgresql://", "postgresql+psycopg://", 1)

    schema_name = f"document_graph_constraint_{uuid4().hex}"
    upgrades = (
        _migration_operation_sql("0032_graph_enrichment_jobs.py"),
        _migration_operation_sql("0033_graph_enrichment_batches.py"),
        _migration_operation_sql("0034_document_graph_strict_fail_closed.py"),
    )
    downgrade = _migration_operation_sql(
        "0034_document_graph_strict_fail_closed.py",
        downgrade=True,
    )
    engine = create_engine(dsn)
    try:
        with engine.begin() as connection:
            _ = connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            _ = connection.execute(text(f'SET LOCAL search_path TO "{schema_name}", public'))
            _ = connection.execute(
                text(
                    """
            CREATE TABLE cell_source_revisions (
                tenant_id TEXT NOT NULL,
                source_id TEXT NOT NULL,
                revision_id UUID NOT NULL,
                PRIMARY KEY (tenant_id, source_id, revision_id)
            );
            CREATE TABLE cells (
                tenant_id TEXT NOT NULL,
                id TEXT NOT NULL,
                user_id TEXT NULL,
                visibility TEXT NOT NULL,
                source_id TEXT NULL,
                source_revision_id UUID NULL,
                source_record_key TEXT NULL,
                content_hash TEXT NULL,
                source_type TEXT NULL,
                PRIMARY KEY (tenant_id, id)
            );
            CREATE TABLE cell_edge_revisions (
                tenant_id TEXT NOT NULL,
                edge_id UUID NOT NULL,
                revision_id UUID NOT NULL,
                PRIMARY KEY (tenant_id, edge_id, revision_id)
            );
            CREATE TABLE cell_sources (
                tenant_id TEXT NOT NULL,
                source_id TEXT NOT NULL,
                current_revision_id UUID NULL,
                state TEXT NOT NULL,
                PRIMARY KEY (tenant_id, source_id)
            );
            CREATE TABLE cell_source_revision_cells (
                tenant_id TEXT NOT NULL,
                source_id TEXT NOT NULL,
                revision_id UUID NOT NULL,
                cell_id TEXT NOT NULL,
                record_key TEXT NOT NULL,
                content_hash TEXT NOT NULL
            );
            """
                )
            )
            for upgrade in upgrades:
                _ = connection.execute(text(upgrade))

            rows = connection.execute(
                text(
                    """
                SELECT pg_get_constraintdef(constraint_row.oid)
                FROM pg_constraint AS constraint_row
                WHERE constraint_row.conrelid = 'graph_enrichment_jobs'::regclass
                  AND constraint_row.conname = 'graph_enrichment_jobs_error_code_check'
                """
                )
            ).all()
            assert len(rows) == 1
            definition = str(rows[0][0])
            assert "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED" in definition
            assert "length(error_code)" not in definition

            with pytest.raises(DBAPIError, match="cannot downgrade strict document graph schema"):
                _ = connection.execute(text(downgrade))
    finally:
        with engine.begin() as connection:
            _ = connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        engine.dispose()

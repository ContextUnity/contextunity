"""Live PostgreSQL proof for documentation visibility migration 0024."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration_live
_DSN = (os.environ.get("BRAIN_TEST_DSN") or "").strip()


class _Operations:
    """Minimal Alembic operations facade bound to one real transaction."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get_bind(self) -> Connection:
        return self._connection

    def execute(self, statement: str) -> None:
        _ = self._connection.execute(text(statement))


def _migration() -> ModuleType:
    path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "0024_documentation_visibility.py"
    )
    spec = importlib.util.spec_from_file_location("_documentation_visibility_migration_live", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _engine_url() -> str:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")
    if _DSN.startswith("postgresql+psycopg://"):
        return _DSN
    if _DSN.startswith("postgresql://"):
        return _DSN.replace("postgresql://", "postgresql+psycopg://", 1)
    return _DSN


def _create_cells(connection: Connection, *, include_visibility: bool = True) -> None:
    visibility_column = ", visibility TEXT NOT NULL" if include_visibility else ""
    _ = connection.execute(
        text(
            f"""CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                source_type TEXT NOT NULL
                {visibility_column}
            )"""
        )
    )


def test_live_clean_chain_adds_visibility_before_reconciliation() -> None:
    engine = create_engine(_engine_url())
    schema = f"doc_visibility_clean_{uuid4().hex}"
    migration = _migration()
    original_op = migration.op
    try:
        with engine.begin() as connection:
            _ = connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            _ = connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            _create_cells(connection, include_visibility=False)
            _ = connection.execute(
                text(
                    """INSERT INTO cells (id, tenant_id, source_type)
                    VALUES ('clean', '_doc', 'documentation')"""
                )
            )
            migration.op = _Operations(connection)
            migration.upgrade()

            assert (
                connection.execute(
                    text("SELECT visibility FROM cells WHERE id = 'clean'")
                ).scalar_one()
                == "tenant"
            )
            receipt = connection.execute(
                text(
                    """SELECT matched, updated, residual, out_of_scope_changed
                    FROM cell_visibility_migration_receipts
                    WHERE migration_id = '0024_documentation_visibility'"""
                )
            ).one()
            assert tuple(receipt) == (0, 0, 0, 0)
    finally:
        migration.op = original_op
        with engine.begin() as connection:
            _ = connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def test_live_upgrade_downgrade_is_bounded_idempotent_and_closed() -> None:
    engine = create_engine(_engine_url())
    schema = f"doc_visibility_{uuid4().hex}"
    migration = _migration()
    original_op = migration.op
    try:
        with engine.begin() as connection:
            _ = connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            _ = connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            _create_cells(connection)
            _ = connection.execute(
                text(
                    """INSERT INTO cells (id, tenant_id, source_type, visibility) VALUES
                    ('target', '_doc', 'documentation', 'internal'),
                    ('legacy-manual', '_doc', 'manual', 'internal'),
                    ('doc-sentinel', '_doc', 'manual', 'tenant'),
                    ('tenant-sentinel', 'tenant-a', 'documentation', 'private')"""
                )
            )
            migration.op = _Operations(connection)
            migration.upgrade()

            rows = dict(
                connection.execute(text("SELECT id, visibility FROM cells ORDER BY id")).all()
            )
            assert rows == {
                "doc-sentinel": "tenant",
                "legacy-manual": "tenant",
                "target": "tenant",
                "tenant-sentinel": "private",
            }
            receipt = connection.execute(
                text(
                    """SELECT matched, updated, residual, out_of_scope_changed
                    FROM cell_visibility_migration_receipts
                    WHERE migration_id = '0024_documentation_visibility'"""
                )
            ).one()
            assert tuple(receipt) == (2, 2, 0, 0)

            migration.upgrade()
            immutable_receipt = connection.execute(
                text(
                    """SELECT matched, updated, residual, out_of_scope_changed
                    FROM cell_visibility_migration_receipts
                    WHERE migration_id = '0024_documentation_visibility'"""
                )
            ).one()
            assert tuple(immutable_receipt) == (2, 2, 0, 0)

            migration.downgrade()
            with pytest.raises(IntegrityError), connection.begin_nested():
                _ = connection.execute(
                    text(
                        """INSERT INTO cells (id, tenant_id, source_type, visibility)
                        VALUES ('invalid', '_doc', 'documentation', 'internal')"""
                    )
                )
    finally:
        migration.op = original_op
        with engine.begin() as connection:
            _ = connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def test_live_upgrade_rolls_back_when_out_of_scope_corruption_blocks_constraint() -> None:
    engine = create_engine(_engine_url())
    schema = f"doc_visibility_rollback_{uuid4().hex}"
    migration = _migration()
    original_op = migration.op
    try:
        with engine.begin() as connection:
            _ = connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            _ = connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            _create_cells(connection)
            _ = connection.execute(
                text(
                    """INSERT INTO cells (id, tenant_id, source_type, visibility) VALUES
                    ('target', '_doc', 'documentation', 'internal'),
                    ('out-of-scope', 'tenant-a', 'manual', 'internal')"""
                )
            )

        with pytest.raises(IntegrityError), engine.begin() as connection:
            _ = connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            migration.op = _Operations(connection)
            migration.upgrade()

        with engine.begin() as connection:
            _ = connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            rows = dict(connection.execute(text("SELECT id, visibility FROM cells")).all())
            assert rows == {"target": "internal", "out-of-scope": "internal"}
            receipt_table = connection.execute(
                text("SELECT to_regclass('cell_visibility_migration_receipts')")
            ).scalar_one()
            assert receipt_table is None
    finally:
        migration.op = original_op
        with engine.begin() as connection:
            _ = connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()

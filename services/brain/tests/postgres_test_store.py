"""Migration-backed ephemeral PostgreSQL stores for Brain tests."""

from __future__ import annotations

import importlib.util
import re
import sys
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from psycopg import AsyncConnection, sql

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store import base

_VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
_GRAPH_REVISIONS = (
    "0032_graph_enrichment_jobs.py",
    "0033_graph_enrichment_batches.py",
    "0034_document_graph_strict_fail_closed.py",
)


def _migration_sql(filename: str) -> tuple[str, ...]:
    statements: list[str] = []
    fake_alembic = ModuleType("alembic")
    setattr(fake_alembic, "op", SimpleNamespace(execute=statements.append))
    real_alembic = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    try:
        path = _VERSIONS / filename
        spec = importlib.util.spec_from_file_location(f"_{path.stem}_test_store", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.upgrade()
    finally:
        if real_alembic is None:
            del sys.modules["alembic"]
        else:
            sys.modules["alembic"] = real_alembic
    return tuple(statements)


@contextmanager
def pre_graph_bootstrap() -> Generator[None]:
    """Bypass only graph DDL and validation for historical bootstrap tests."""
    build_schema_sql = base.build_schema_sql
    build_rls_sql = base.build_rls_sql

    def pre_graph_schema_sql(*, vector_dim: int) -> list[str]:
        return [
            statement
            for statement in build_schema_sql(vector_dim=vector_dim)
            if "graph_enrichment_" not in statement
        ]

    def pre_graph_rls_sql() -> list[str]:
        graph_cell_predicate = re.compile(
            r"\s+AND NOT EXISTS \(\s+SELECT 1\s+"
            r"FROM graph_enrichment_batch_cells AS graph_cell\s+"
            r"WHERE graph_cell\.tenant_id = cells\.tenant_id\s+"
            r"AND graph_cell\.cell_id = cells\.id\s+\)"
        )
        statements: list[str] = []
        for statement in build_rls_sql():
            historical = graph_cell_predicate.sub("", statement)
            if "graph_enrichment_" not in historical:
                statements.append(historical)
        return statements

    with (
        patch.object(base, "build_schema_sql", pre_graph_schema_sql),
        patch.object(base, "build_rls_sql", pre_graph_rls_sql),
        patch.object(base, "build_graph_enrichment_schema_validation_sql", return_value="SELECT 1"),
        patch.object(
            base,
            "build_graph_enrichment_batch_schema_validation_sql",
            return_value="SELECT 1",
        ),
    ):
        yield


async def bootstrap_pre_graph_schema(store: PostgresBrainStore, *, vector_dim: int = 8) -> None:
    """Create the historical pre-graph runtime schema."""
    with pre_graph_bootstrap():
        await store.ensure_schema(
            vector_dim=vector_dim,
            allow_canonical_lifecycle_bootstrap=True,
        )


async def apply_graph_migrations(dsn: str, schema: str) -> None:
    connection = await AsyncConnection.connect(dsn, autocommit=True)
    try:
        await connection.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
        )
        for revision in _GRAPH_REVISIONS:
            for statement in _migration_sql(revision):
                await connection.execute(statement.encode())
    finally:
        await connection.close()


@asynccontextmanager
async def migrated_postgres_store(
    dsn: str,
    schema: str,
    *,
    vector_dim: int = 8,
    pool_min_size: int = 1,
    pool_max_size: int = 1,
) -> AsyncGenerator[PostgresBrainStore]:
    """Bootstrap the pre-graph baseline, then apply graph migrations."""
    store = PostgresBrainStore(
        dsn=dsn,
        schema=schema,
        pool_min_size=pool_min_size,
        pool_max_size=pool_max_size,
    )
    try:
        await bootstrap_pre_graph_schema(store, vector_dim=vector_dim)
        await apply_graph_migrations(dsn, schema)
        yield store
    finally:
        try:
            await store.close()
        finally:
            admin = await AsyncConnection.connect(dsn, autocommit=True)
            try:
                await admin.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )
            finally:
                await admin.close()

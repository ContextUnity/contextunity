"""Live PostgreSQL BrainCell durable-hash preflight proof."""

from __future__ import annotations

from uuid import uuid4

import pytest
from postgres_test_store import (  # pyright: ignore[reportMissingImports, reportUnknownVariableType]
    pre_graph_bootstrap,
)

from contextunity.brain.storage.postgres import PostgresBrainStore


@pytest.mark.asyncio
async def test_postgres_startup_rejects_content_hash_schema_tampering_without_rewriting(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, errors, sql

    schema = f"braincell_hash_preflight_{uuid4().hex}"
    store = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        with pre_graph_bootstrap():
            await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
    finally:
        await store.close()

    admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
    try:
        _ = await admin.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
        )
        _ = await admin.execute("ALTER TABLE cells ALTER COLUMN content_hash DROP NOT NULL")
        _ = await admin.execute(
            """
            INSERT INTO cells
              (id, tenant_id, cell_kind, source_type, content, content_hash)
            VALUES (%s, 'tenant-a', 'concept', 'manual', 'legacy content', NULL)
            """,
            (str(uuid4()),),
        )
    finally:
        await admin.close()

    restarted = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        with pytest.raises(
            errors.RaiseException,
            match="malformed canonical lifecycle blocks runtime bootstrap",
        ):
            with pre_graph_bootstrap():
                await restarted.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
    finally:
        await restarted.close()

    admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
    try:
        _ = await admin.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
        )
        cursor = await admin.execute("SELECT content_hash FROM cells")
        assert await cursor.fetchone() == (None,)
        _ = await admin.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
    finally:
        await admin.close()

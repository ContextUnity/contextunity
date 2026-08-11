"""Live PostgreSQL proof that runtime schema preflight is atomic."""

from __future__ import annotations

from uuid import uuid4

import pytest

from contextunity.brain.storage.postgres import PostgresBrainStore


@pytest.mark.asyncio
async def test_trace_preflight_collision_rolls_back_every_earlier_rename(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"preflight_atomicity_{uuid4().hex}"
    admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
    store = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        await admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        await admin.execute(
            sql.SQL("CREATE TABLE {}.agent_traces (id UUID PRIMARY KEY)").format(
                sql.Identifier(schema)
            )
        )
        await admin.execute(
            sql.SQL("CREATE TABLE {}.execution_traces (id UUID PRIMARY KEY)").format(
                sql.Identifier(schema)
            )
        )

        with pytest.raises(Exception, match="parallel legacy|already exists"):
            await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)

        cursor = await admin.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = %s
              AND table_name IN ('agent_traces', 'event_journal', 'execution_traces')
            ORDER BY table_name
            """,
            (schema,),
        )
        assert [row[0] for row in await cursor.fetchall()] == [
            "agent_traces",
            "execution_traces",
        ]
    finally:
        await store.close()
        await admin.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await admin.close()

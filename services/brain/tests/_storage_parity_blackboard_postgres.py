"""Behavior-preserving BlackboardPostgresParity storage parity cases."""

from __future__ import annotations

import pytest
from services.brain.tests._storage_parity_support import (
    TENANT,
)

from contextunity.brain.storage.postgres.store import PostgresBrainStore


class BlackboardPostgresParityMixin:
    """Postgres-specific regression: id/created_at come back from psycopg3 as
    native UUID/datetime objects, not str. A prior bug used ``as_str()``
    (which only accepts already-string values) on these fields, silently
    returning "" for both on every real Postgres read — masked by every
    other test in this class running against SQLite, where these columns
    are stored as TEXT and never hit the same code path.
    """

    @pytest.mark.asyncio
    async def test_read_returns_real_id_and_created_at(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        written = await postgres_store.write_blackboard(
            tenant_id=TENANT,
            scope_path="pg.regression",
            content={"k": "v"},
        )
        records = await postgres_store.read_blackboard(ids=[str(written["id"])], tenant_id=TENANT)
        assert len(records) == 1
        assert records[0]["id"] == written["id"]
        assert records[0]["id"] != ""
        assert records[0]["created_at"] != ""

    @pytest.mark.asyncio
    async def test_ttl_expiry_and_expired_count(self, postgres_store: PostgresBrainStore) -> None:
        alive = await postgres_store.write_blackboard(
            tenant_id=TENANT, scope_path="pg.alive", content={}
        )
        expiring = await postgres_store.write_blackboard(
            tenant_id=TENANT, scope_path="pg.expiring", content={}, ttl_seconds=1
        )
        async with await postgres_store.tenant_connection(TENANT) as conn:
            updated = await conn.execute(
                """
                UPDATE blackboard
                SET ttl_until = now() - interval '1 second'
                WHERE id = %s AND tenant_id = %s
                """,
                (str(expiring["id"]), TENANT),
            )
        assert updated.rowcount == 1
        records = await postgres_store.read_blackboard(
            ids=[str(alive["id"]), str(expiring["id"])], tenant_id=TENANT
        )
        assert len(records) == 1
        assert records[0]["id"] == alive["id"]

        deleted = await postgres_store.prune_expired_blackboard(tenant_id=TENANT)
        assert deleted >= 1

    @pytest.mark.asyncio
    async def test_batch_read_ten_ids(self, postgres_store: PostgresBrainStore) -> None:
        ids: list[str] = []
        for i in range(10):
            written = await postgres_store.write_blackboard(
                tenant_id=TENANT, scope_path=f"pg.batch{i}", content={"i": i}
            )
            ids.append(str(written["id"]))
        records = await postgres_store.read_blackboard(ids=ids, tenant_id=TENANT)
        assert len(records) == 10

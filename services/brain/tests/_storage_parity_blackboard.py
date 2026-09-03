"""Behavior-preserving BlackboardParity storage parity cases."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from services.brain.tests._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
class BlackboardParityMixin:
    """Blackboard: write → read → tenant isolation → TTL expiry."""

    async def test_write_and_read(self, sqlite_store: SqliteBrainStore) -> None:
        result = await sqlite_store.write_blackboard(
            tenant_id=TENANT,
            scope_path="graph.step1",
            content={"key": "value"},
            metadata={"source": "test"},
            created_by="agent-x",
        )

        assert "id" in result
        assert result["scope_path"] == "graph.step1"
        assert "created_at" in result

        records = await sqlite_store.read_blackboard(
            ids=[str(result["id"])],
            tenant_id=TENANT,
        )

        assert len(records) == 1
        assert records[0]["id"] == result["id"]
        assert records[0]["content"] == {"key": "value"}
        assert records[0]["metadata"] == {"source": "test"}
        assert records[0]["scope_path"] == "graph.step1"
        assert records[0]["created_by"] == "agent-x"

    async def test_tenant_isolation(self, sqlite_store: SqliteBrainStore) -> None:
        """Records from one tenant must not leak to another."""
        result = await sqlite_store.write_blackboard(
            tenant_id=TENANT,
            scope_path="secret.data",
            content={"classified": True},
        )

        # Same ID, wrong tenant → empty
        records = await sqlite_store.read_blackboard(
            ids=[str(result["id"])],
            tenant_id=OTHER_TENANT,
        )
        assert records == []

    async def test_expiry_prune_distinguishes_persisted_from_absent(
        self, sqlite_store: SqliteBrainStore
    ) -> None:
        """Public reads and prune distinguish expired, absent, and isolated ids."""
        expired = await sqlite_store.write_blackboard(
            tenant_id=TENANT,
            scope_path="expiring",
            content={},
            ttl_seconds=1,
        )
        alive = await sqlite_store.write_blackboard(
            tenant_id=TENANT,
            scope_path="alive",
            content={},
        )
        expired_at = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        with sqlite3.connect(sqlite_store.db_path) as db:
            updated = db.execute(
                "UPDATE blackboard SET ttl_until = ? WHERE id = ? AND tenant_id = ?",
                (expired_at, str(expired["id"]), TENANT),
            )
        assert updated.rowcount == 1

        never_existed = "00000000-0000-0000-0000-000000000000"
        expired_and_absent = await sqlite_store.read_blackboard(
            ids=[str(expired["id"]), never_existed], tenant_id=TENANT
        )
        assert expired_and_absent == []

        live_records = await sqlite_store.read_blackboard(ids=[str(alive["id"])], tenant_id=TENANT)
        assert [record["id"] for record in live_records] == [alive["id"]]
        assert (
            await sqlite_store.read_blackboard(ids=[str(alive["id"])], tenant_id=OTHER_TENANT) == []
        )

        assert await sqlite_store.prune_expired_blackboard(tenant_id=TENANT) == 1
        assert (
            await sqlite_store.read_blackboard(
                ids=[str(expired["id"]), never_existed], tenant_id=TENANT
            )
            == []
        )
        remaining_live_records = await sqlite_store.read_blackboard(
            ids=[str(alive["id"])], tenant_id=TENANT
        )
        assert [record["id"] for record in remaining_live_records] == [alive["id"]]

    async def test_read_empty_ids(self, sqlite_store: SqliteBrainStore) -> None:
        records = await sqlite_store.read_blackboard(ids=[], tenant_id=TENANT)
        assert records == []

    async def test_read_nonexistent_id(self, sqlite_store: SqliteBrainStore) -> None:
        records = await sqlite_store.read_blackboard(
            ids=["nonexistent-uuid"],
            tenant_id=TENANT,
        )
        assert records == []

    async def test_multiple_records_batch_read(self, sqlite_store: SqliteBrainStore) -> None:
        ids: list[str] = []
        for i in range(3):
            record = await sqlite_store.write_blackboard(
                tenant_id=TENANT,
                scope_path=f"batch.step{i}",
                content={"index": i},
            )
            ids.append(str(record["id"]))

        records = await sqlite_store.read_blackboard(ids=ids, tenant_id=TENANT)
        assert len(records) == 3

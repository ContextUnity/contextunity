"""Behavior-preserving BlackboardParity storage parity cases."""

from __future__ import annotations

import time

from ._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
)


class BlackboardParityMixin:
    """Blackboard: write → read → tenant isolation → TTL expiry."""

    def test_write_and_read(self, sqlite_store, run):
        result = run(
            sqlite_store.write_blackboard(
                tenant_id=TENANT,
                scope_path="graph.step1",
                content={"key": "value"},
                metadata={"source": "test"},
                created_by="agent-x",
            )
        )

        assert "id" in result
        assert result["scope_path"] == "graph.step1"
        assert "created_at" in result

        records = run(
            sqlite_store.read_blackboard(
                ids=[result["id"]],
                tenant_id=TENANT,
            )
        )

        assert len(records) == 1
        assert records[0]["id"] == result["id"]
        assert records[0]["content"] == {"key": "value"}
        assert records[0]["metadata"] == {"source": "test"}
        assert records[0]["scope_path"] == "graph.step1"
        assert records[0]["created_by"] == "agent-x"

    def test_tenant_isolation(self, sqlite_store, run):
        """Records from one tenant must not leak to another."""
        result = run(
            sqlite_store.write_blackboard(
                tenant_id=TENANT,
                scope_path="secret.data",
                content={"classified": True},
            )
        )

        # Same ID, wrong tenant → empty
        records = run(
            sqlite_store.read_blackboard(
                ids=[result["id"]],
                tenant_id=OTHER_TENANT,
            )
        )
        assert records == []

    def test_ttl_expiry(self, sqlite_store, run):
        """Expired records must be excluded from reads and prunable."""
        result = run(
            sqlite_store.write_blackboard(
                tenant_id=TENANT,
                scope_path="ephemeral",
                content={"temp": True},
                ttl_seconds=1,
            )
        )

        # Immediately readable
        records = run(
            sqlite_store.read_blackboard(
                ids=[result["id"]],
                tenant_id=TENANT,
            )
        )
        assert len(records) == 1

        # Wait for TTL to expire
        time.sleep(1.1)

        # Now excluded from reads
        records = run(
            sqlite_store.read_blackboard(
                ids=[result["id"]],
                tenant_id=TENANT,
            )
        )
        assert records == []

        # Prunable
        deleted = run(sqlite_store.prune_expired_blackboard(tenant_id=TENANT))
        assert deleted >= 1

    def test_expired_ref_is_distinguished_from_never_existed(self, sqlite_store, run, caplog):
        """The expired-ref count must reflect existing-but-expired ids only,
        not ids that never existed — distinct metrics for observability."""
        expired = run(
            sqlite_store.write_blackboard(
                tenant_id=TENANT,
                scope_path="expiring",
                content={},
                ttl_seconds=1,
            )
        )
        alive = run(
            sqlite_store.write_blackboard(
                tenant_id=TENANT,
                scope_path="alive",
                content={},
            )
        )
        time.sleep(1.1)

        import logging

        with caplog.at_level(logging.DEBUG, logger="contextunity.brain.storage.sqlite.blackboard"):
            records = run(
                sqlite_store.read_blackboard(
                    ids=[expired["id"], alive["id"], "00000000-0000-0000-0000-000000000000"],
                    tenant_id=TENANT,
                )
            )
        assert len(records) == 1
        assert records[0]["id"] == alive["id"]
        assert any("expired=1" in r.message for r in caplog.records)

    def test_read_empty_ids(self, sqlite_store, run):
        records = run(sqlite_store.read_blackboard(ids=[], tenant_id=TENANT))
        assert records == []

    def test_read_nonexistent_id(self, sqlite_store, run):
        records = run(
            sqlite_store.read_blackboard(
                ids=["nonexistent-uuid"],
                tenant_id=TENANT,
            )
        )
        assert records == []

    def test_multiple_records_batch_read(self, sqlite_store, run):
        ids = []
        for i in range(3):
            r = run(
                sqlite_store.write_blackboard(
                    tenant_id=TENANT,
                    scope_path=f"batch.step{i}",
                    content={"index": i},
                )
            )
            ids.append(r["id"])

        records = run(sqlite_store.read_blackboard(ids=ids, tenant_id=TENANT))
        assert len(records) == 3

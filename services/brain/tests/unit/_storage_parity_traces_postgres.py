"""Behavior-preserving ExecutionTracePostgresParity storage parity cases."""

from __future__ import annotations

from uuid import uuid4

import pytest

from contextunity.brain.core.exceptions import BrainValidationError

from ._storage_parity_support import (
    BRAIN_TEST_DSN,
    _redigest,
    _terminal_trace,
)


@pytest.mark.skipif(
    not BRAIN_TEST_DSN,
    reason="BRAIN_TEST_DSN not set — skipping Postgres execution trace parity",
)
class ExecutionTracePostgresParityMixin:
    """Run the terminal receipt/conflict/tenant contract on live Postgres."""

    @pytest.mark.asyncio
    async def test_terminal_finalization_matches_sqlite_contract(self, postgres_store) -> None:
        tenant = f"trace-parity-{uuid4().hex}"
        terminal = _terminal_trace(tenant_id=tenant)

        created = await postgres_store.finalize_execution_trace(terminal_trace=terminal)
        duplicate = await postgres_store.finalize_execution_trace(terminal_trace=terminal)

        assert created == {
            "trace_id": terminal["trace_id"],
            "graph_run_id": terminal["graph_run_id"],
            "digest": terminal["digest"],
            "outcome": "created",
        }
        assert duplicate == {**created, "outcome": "duplicate"}
        rows = await postgres_store.get_traces(tenant_id=tenant)
        assert len(rows) == 1
        assert rows[0]["id"] == terminal["trace_id"]
        assert rows[0]["trace_schema_version"] == "contextunity.execution-trace/v2"
        assert rows[0]["control_evidence"] == terminal["control_evidence"]
        assert await postgres_store.get_traces(tenant_id=f"other-{tenant}") == []
        assert await postgres_store.get_traces(tenant_id=tenant, user_id="user-b") == []
        assert len(await postgres_store.get_traces(tenant_id=tenant, user_id="user-a")) == 1
        assert len(await postgres_store.get_traces(tenant_id=tenant, session_id="session-a")) == 1

        conflicting = dict(terminal)
        conflicting["agent_id"] = "different-agent"
        _redigest(conflicting)
        with pytest.raises(BrainValidationError, match="conflicting terminal trace"):
            await postgres_store.finalize_execution_trace(terminal_trace=conflicting)
        unchanged = await postgres_store.get_traces(tenant_id=tenant)
        assert unchanged[0]["agent_id"] == "router-agent"

    @pytest.mark.asyncio
    async def test_retention_preserves_recent_and_other_tenant_rows(self, postgres_store) -> None:
        tenant = f"trace-retention-{uuid4().hex}"
        other_tenant = f"trace-retention-other-{uuid4().hex}"
        old = _terminal_trace(tenant_id=tenant)
        recent = _terminal_trace(tenant_id=tenant)
        other = _terminal_trace(tenant_id=other_tenant)
        for terminal in (old, recent, other):
            _ = await postgres_store.finalize_execution_trace(terminal_trace=terminal)
        async with await postgres_store.tenant_connection("*", user_id="*") as conn:
            _ = await conn.execute(
                """
                UPDATE execution_traces SET created_at = now() - interval '60 days'
                WHERE id = ANY(%(ids)s)
                """,
                {"ids": [old["trace_id"], other["trace_id"]]},
            )

        assert (
            await postgres_store.delete_old_execution_traces(tenant_id=tenant, older_than_days=30)
            == 1
        )
        remaining = await postgres_store.get_traces(tenant_id=tenant)
        assert [row["id"] for row in remaining] == [recent["trace_id"]]
        assert len(await postgres_store.get_traces(tenant_id=other_tenant)) == 1

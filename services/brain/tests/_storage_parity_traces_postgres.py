"""Behavior-preserving ExecutionTracePostgresParity storage parity cases."""

from __future__ import annotations

from uuid import uuid4

import pytest
from services.brain.tests._storage_parity_support import (
    _redigest,
    _terminal_trace,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.postgres import PostgresBrainStore


class ExecutionTracePostgresParityMixin:
    """Run the terminal receipt/conflict/tenant contract on live Postgres."""

    @pytest.mark.asyncio
    async def test_terminal_finalization_matches_sqlite_contract(
        self, postgres_store: PostgresBrainStore
    ) -> None:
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
        rows = await postgres_store.get_traces(tenant_id=tenant, user_id="user-a")
        assert len(rows) == 1
        assert rows[0]["id"] == terminal["trace_id"]
        assert rows[0]["trace_schema_version"] == "contextunity.execution-trace/v2"
        assert rows[0]["control_evidence"] == terminal["control_evidence"]
        assert await postgres_store.get_traces(tenant_id=f"other-{tenant}", user_id="user-a") == []
        assert await postgres_store.get_traces(tenant_id=tenant, user_id="user-b") == []
        assert len(await postgres_store.get_traces(tenant_id=tenant, user_id="user-a")) == 1
        assert (
            len(
                await postgres_store.get_traces(
                    tenant_id=tenant, user_id="user-a", session_id="session-a"
                )
            )
            == 1
        )

        conflicting = dict(terminal)
        conflicting["agent_id"] = "different-agent"
        _redigest(conflicting)
        with pytest.raises(BrainValidationError, match="conflicting terminal trace"):
            await postgres_store.finalize_execution_trace(terminal_trace=conflicting)
        unchanged = await postgres_store.get_traces(tenant_id=tenant, user_id="user-a")
        assert unchanged[0]["agent_id"] == "router-agent"

    @pytest.mark.asyncio
    async def test_retention_preserves_recent_and_other_tenant_rows(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        tenant = f"trace-retention-{uuid4().hex}"
        other_tenant = f"trace-retention-other-{uuid4().hex}"
        old = _terminal_trace(tenant_id=tenant)
        recent = _terminal_trace(tenant_id=tenant)
        other = _terminal_trace(tenant_id=other_tenant)
        for terminal in (old, recent, other):
            _ = await postgres_store.finalize_execution_trace(terminal_trace=terminal)
        async with await postgres_store.admin_connection() as conn:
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
        remaining = await postgres_store.get_traces(tenant_id=tenant, user_id="user-a")
        assert [row["id"] for row in remaining] == [recent["trace_id"]]
        assert len(await postgres_store.get_traces(tenant_id=other_tenant, user_id="user-a")) == 1

    @pytest.mark.asyncio
    async def test_get_traces_blank_mismatched_and_unbound_fail_closed(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        tenant = f"trace-user-bind-{uuid4().hex}"
        bound = await postgres_store.log_trace(
            tenant_id=tenant, agent_id="bound", session_id="s1", user_id="user-a"
        )
        unbound = await postgres_store.log_trace(
            tenant_id=tenant, agent_id="unbound", session_id="s1"
        )
        other = await postgres_store.log_trace(
            tenant_id=tenant, agent_id="other", session_id="s1", user_id="user-b"
        )

        with pytest.raises(BrainValidationError, match="user binding denied"):
            await postgres_store.get_traces(tenant_id=tenant, user_id="")
        with pytest.raises(BrainValidationError, match="user binding denied"):
            await postgres_store.get_traces(tenant_id=tenant, user_id="   ")

        owner_rows = await postgres_store.get_traces(
            tenant_id=tenant, user_id="user-a", session_id="s1"
        )
        other_rows = await postgres_store.get_traces(tenant_id=tenant, user_id="user-b", limit=20)
        assert [row["id"] for row in owner_rows] == [bound]
        assert [row["id"] for row in other_rows] == [other]
        assert unbound not in {str(row["id"]) for row in owner_rows + other_rows}

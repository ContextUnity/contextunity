"""Behavior-preserving ExecutionTracePostgresParity storage parity cases."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.types import JsonDict, JsonValue, is_json_dict
from services.brain.tests._storage_parity_support import (
    _redigest,
    _terminal_trace,
    _v1_graph_first_terminal_trace,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.admin import PostgresAdminOps


def _trace_id(trace: JsonDict) -> str:
    """Return the required terminal trace identifier from a JSON trace fixture."""
    trace_id = trace.get("trace_id")
    assert isinstance(trace_id, str)
    return trace_id


def _brain_reads(trace: JsonDict) -> list[JsonValue]:
    """Return the closed Brain-read list from terminal control evidence."""
    control_evidence = trace.get("control_evidence")
    assert is_json_dict(control_evidence)
    brain_reads = control_evidence.get("brain_reads")
    assert isinstance(brain_reads, list)
    return brain_reads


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
        assert rows[0]["trace_schema_version"] == "contextunity.execution-trace/v1"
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
    async def test_v1_detail_readback_matches_sqlite_and_detects_omitted_evidence(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        """Live Postgres preserves the v1-only safe readback contract."""
        tenant = f"trace-v1-detail-{uuid4().hex}"
        terminal = _v1_graph_first_terminal_trace(tenant_id=tenant)
        _ = await postgres_store.finalize_execution_trace(terminal_trace=terminal)
        admin_ops = PostgresAdminOps(postgres_store)

        trace_id = _trace_id(terminal)
        detail = await admin_ops.get_trace_details(trace_id, tenant_id=tenant)
        assert detail is not None
        assert detail["control_evidence"] == {"brain_reads": _brain_reads(terminal)}
        assert await admin_ops.get_trace_details(trace_id, tenant_id=f"other-{tenant}") is None

        listed, total = await admin_ops.search_traces(
            tenant_id=tenant,
            agent_id=None,
            hours=None,
            limit=10,
            offset=0,
        )
        assert total == 1
        assert "control_evidence" not in listed[0]
        session_rows = await admin_ops.get_session_traces(session_id="session-a", tenant_id=tenant)
        assert len(session_rows) == 1
        assert "control_evidence" not in session_rows[0]

        empty = _terminal_trace(tenant_id=tenant)
        _ = await postgres_store.finalize_execution_trace(terminal_trace=empty)
        empty_detail = await admin_ops.get_trace_details(_trace_id(empty), tenant_id=tenant)
        assert empty_detail is not None
        assert empty_detail["control_evidence"] == {"brain_reads": []}

        async with await postgres_store.admin_connection() as conn:
            _ = await conn.execute(
                "UPDATE execution_traces SET control_evidence = '{}'::jsonb "
                "WHERE id::text = %(trace_id)s",
                {"trace_id": trace_id},
            )
        omitted = await admin_ops.get_trace_details(trace_id, tenant_id=tenant)
        assert omitted is not None
        assert _brain_reads(omitted) == []

    @pytest.mark.asyncio
    async def test_v1_scope_is_recomputed_and_persisted(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        """Live Postgres keeps only the identity-derived terminal project root."""
        tenant = f"trace-v1-scope-{uuid4().hex}"
        terminal = _terminal_trace(tenant_id=tenant)
        _ = await postgres_store.finalize_execution_trace(terminal_trace=terminal)
        rows = await postgres_store.get_traces(tenant_id=tenant, user_id="user-a")
        metadata = rows[0].get("metadata")
        assert is_json_dict(metadata)
        assert metadata.get("source_scope_path") == terminal["source_scope_path"]

        tampered = dict(terminal)
        tampered["graph_run_id"] = str(uuid4())
        tampered["source_scope_path"] = "tenant_X.project_Y"
        _redigest(tampered)
        with pytest.raises(BrainValidationError, match="terminal trace is invalid"):
            await postgres_store.finalize_execution_trace(terminal_trace=tampered)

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
        bound = _terminal_trace(
            tenant_id=tenant, agent_id="bound", session_id="s1", user_id="user-a"
        )
        unbound = _terminal_trace(
            tenant_id=tenant, agent_id="unbound", session_id="s1", user_id=None
        )
        other = _terminal_trace(
            tenant_id=tenant, agent_id="other", session_id="s1", user_id="user-b"
        )
        for terminal in (bound, unbound, other):
            _ = await postgres_store.finalize_execution_trace(terminal_trace=terminal)

        with pytest.raises(BrainValidationError, match="user binding denied"):
            await postgres_store.get_traces(tenant_id=tenant, user_id="")
        with pytest.raises(BrainValidationError, match="user binding denied"):
            await postgres_store.get_traces(tenant_id=tenant, user_id="   ")

        owner_rows = await postgres_store.get_traces(
            tenant_id=tenant, user_id="user-a", session_id="s1"
        )
        other_rows = await postgres_store.get_traces(tenant_id=tenant, user_id="user-b", limit=20)
        assert [row["id"] for row in owner_rows] == [bound["trace_id"]]
        assert [row["id"] for row in other_rows] == [other["trace_id"]]
        assert unbound["trace_id"] not in {str(row["id"]) for row in owner_rows + other_rows}

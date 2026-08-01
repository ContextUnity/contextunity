"""Behavior-preserving TracesParity storage parity cases."""

from __future__ import annotations

import pytest

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.payloads.memory import LogTracePayload

from ._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
    _redigest,
    _terminal_trace,
)


class TracesParityMixin:
    """Traces: log → get with filters."""

    def test_log_and_get(self, sqlite_store, run):
        trace_id = run(
            sqlite_store.log_trace(
                tenant_id=TENANT,
                agent_id="gardener",
                session_id="sess-1",
                graph_name="product_writer",
                tool_calls=[{"name": "search", "args": {}}],
                token_usage={"prompt": 100, "completion": 50},
                timing_ms=1200,
                metadata={"model": "gpt-4"},
            )
        )

        assert isinstance(trace_id, str)
        assert len(trace_id) == 36  # UUID

        traces = run(sqlite_store.get_traces(tenant_id=TENANT))
        assert len(traces) >= 1
        t = traces[0]
        assert t["agent_id"] == "gardener"
        assert t["graph_name"] == "product_writer"
        assert t["tool_calls"] == [{"name": "search", "args": {}}]

    def test_filter_by_agent(self, sqlite_store, run):
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="agent-a"))
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="agent-b"))

        traces = run(sqlite_store.get_traces(tenant_id=TENANT, agent_id="agent-a"))
        assert all(t["agent_id"] == "agent-a" for t in traces)

    def test_filter_by_session(self, sqlite_store, run):
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="x", session_id="s1"))
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="x", session_id="s2"))

        traces = run(sqlite_store.get_traces(tenant_id=TENANT, session_id="s1"))
        assert all(t["session_id"] == "s1" for t in traces)

    def test_tenant_isolation(self, sqlite_store, run):
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="secret"))
        traces = run(sqlite_store.get_traces(tenant_id=OTHER_TENANT))
        assert traces == []

    def test_terminal_finalization_receipt_is_durable_and_idempotent(self, sqlite_store, run):
        terminal = _terminal_trace()
        created = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        duplicate = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))

        assert created == {
            "trace_id": terminal["trace_id"],
            "graph_run_id": terminal["graph_run_id"],
            "digest": terminal["digest"],
            "outcome": "created",
        }
        assert duplicate == {**created, "outcome": "duplicate"}
        rows = run(sqlite_store.get_traces(tenant_id=TENANT))
        assert len(rows) == 1
        assert rows[0]["id"] == terminal["trace_id"]
        assert rows[0]["trace_schema_version"] == "contextunity.execution-trace/v2"
        assert rows[0]["control_evidence"] == terminal["control_evidence"]

    def test_terminal_plan_lineage_is_preserved_in_durable_trace_metadata(self, sqlite_store, run):
        terminal = _terminal_trace()
        terminal.update(
            {
                "plan_id": "plan-2",
                "plan_revision": 2,
                "parent_plan_id": "plan-1",
                "parent_plan_revision": 1,
                "replan_ref": "44444444-4444-4444-8444-444444444444",
            }
        )
        _redigest(terminal)

        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))

        row = run(sqlite_store.get_traces(tenant_id=TENANT))[0]
        assert row["metadata"] == {
            "project_id": "project-a",
            "registration_hash": None,
            "plan_id": "plan-2",
            "plan_revision": 2,
            "parent_plan_id": "plan-1",
            "parent_plan_revision": 1,
            "replan_ref": "44444444-4444-4444-8444-444444444444",
        }

    def test_payload_validation_preserves_router_digest_input(self, sqlite_store, run):
        terminal = _terminal_trace()
        validated = LogTracePayload.model_validate({"terminal_trace": terminal})
        assert validated.terminal_trace is not None
        terminal_wire = validated.terminal_trace.model_dump(mode="json", exclude_unset=True)

        receipt = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal_wire))

        assert receipt["digest"] == terminal["digest"]
        assert "registration_hash" not in terminal_wire

    def test_terminal_finalization_rejects_conflicting_digest_without_overwrite(
        self, sqlite_store, run
    ):
        terminal = _terminal_trace()
        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        conflicting = dict(terminal)
        conflicting["agent_id"] = "different-agent"
        _redigest(conflicting)

        with pytest.raises(BrainValidationError, match="conflicting terminal trace"):
            run(sqlite_store.finalize_execution_trace(terminal_trace=conflicting))
        rows = run(sqlite_store.get_traces(tenant_id=TENANT))
        assert rows[0]["agent_id"] == "router-agent"

    def test_terminal_trace_is_tenant_scoped(self, sqlite_store, run):
        terminal = _terminal_trace(tenant_id=TENANT)
        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        assert run(sqlite_store.get_traces(tenant_id=OTHER_TENANT)) == []
        assert run(sqlite_store.get_traces(tenant_id=TENANT, user_id="user-b")) == []
        assert len(run(sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a"))) == 1
        assert len(run(sqlite_store.get_traces(tenant_id=TENANT, session_id="session-a"))) == 1

    def test_execution_trace_retention_is_age_and_tenant_scoped(self, sqlite_store, run):
        old = _terminal_trace(tenant_id=TENANT)
        recent = _terminal_trace(tenant_id=TENANT)
        other = _terminal_trace(tenant_id=OTHER_TENANT)
        for terminal in (old, recent, other):
            _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        with sqlite_store.get_sqlite_connection() as db:
            _ = db.execute(
                "UPDATE execution_traces SET created_at = datetime('now', '-60 days') "
                "WHERE id IN (?, ?)",
                (old["trace_id"], other["trace_id"]),
            )
            db.commit()

        assert (
            run(sqlite_store.delete_old_execution_traces(tenant_id=TENANT, older_than_days=30)) == 1
        )
        remaining = run(sqlite_store.get_traces(tenant_id=TENANT))
        assert [row["id"] for row in remaining] == [recent["trace_id"]]
        assert len(run(sqlite_store.get_traces(tenant_id=OTHER_TENANT))) == 1

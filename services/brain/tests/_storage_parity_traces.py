"""Behavior-preserving TracesParity storage parity cases."""

from __future__ import annotations

import pytest
from contextunity.core.types import JsonDict, JsonValue, is_json_dict
from pydantic import ValidationError
from services.brain.tests._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
    AsyncRunner,
    SqliteBrainStore,
    _redigest,
    _terminal_trace,
    _v7_graph_first_terminal_trace,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.payloads.memory import LogTracePayload
from contextunity.brain.payloads.trace_queries import GET_TRACES_MAX_LIMIT, GetTracesPayload
from contextunity.brain.storage.sqlite.admin_ops import SqliteAdminOps

OWNER = "user-a"
OTHER_USER = "user-b"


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


class TracesParityMixin:
    """Traces: log → get with filters."""

    def test_log_and_get(self, sqlite_store: SqliteBrainStore, run: AsyncRunner) -> None:
        trace_id = run(
            sqlite_store.log_trace(
                tenant_id=TENANT,
                agent_id="gardener",
                session_id="sess-1",
                user_id=OWNER,
                graph_name="product_writer",
                tool_calls=[{"name": "search", "args": {}}],
                token_usage={"prompt": 100, "completion": 50},
                timing_ms=1200,
                metadata={"model": "gpt-4"},
            )
        )

        assert isinstance(trace_id, str)
        assert len(trace_id) == 36  # UUID

        traces = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER))
        assert len(traces) >= 1
        t = traces[0]
        assert t["agent_id"] == "gardener"
        assert t["graph_name"] == "product_writer"
        assert t["tool_calls"] == [{"name": "search", "args": {}}]

    def test_filter_by_agent(self, sqlite_store: SqliteBrainStore, run: AsyncRunner) -> None:
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="agent-a", user_id=OWNER))
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="agent-b", user_id=OWNER))

        traces = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER, agent_id="agent-a"))
        assert all(t["agent_id"] == "agent-a" for t in traces)

    def test_filter_by_session(self, sqlite_store: SqliteBrainStore, run: AsyncRunner) -> None:
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="x", session_id="s1", user_id=OWNER))
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="x", session_id="s2", user_id=OWNER))

        traces = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER, session_id="s1"))
        assert all(t["session_id"] == "s1" for t in traces)

    def test_tenant_isolation(self, sqlite_store: SqliteBrainStore, run: AsyncRunner) -> None:
        run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="secret", user_id=OWNER))
        traces = run(sqlite_store.get_traces(tenant_id=OTHER_TENANT, user_id=OWNER))
        assert traces == []

    def test_terminal_finalization_receipt_is_durable_and_idempotent(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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
        rows = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER))
        assert len(rows) == 1
        assert rows[0]["id"] == terminal["trace_id"]
        assert rows[0]["trace_schema_version"] == "contextunity.execution-trace/v2"
        assert rows[0]["control_evidence"] == terminal["control_evidence"]

    def test_v7_detail_readback_is_strict_and_detects_omitted_evidence(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        """Admin detail returns only v7's closed graph-first evidence.

        Mutation detected: removing the persisted control evidence turns the
        required graph-first readback empty.
        """
        terminal = _v7_graph_first_terminal_trace()
        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        admin_ops = SqliteAdminOps(sqlite_store)

        trace_id = _trace_id(terminal)
        detail = admin_ops.get_trace_details(trace_id, tenant_id=TENANT)
        assert detail is not None
        assert detail["control_evidence"] == {"brain_reads": _brain_reads(terminal)}
        assert admin_ops.get_trace_details(trace_id, tenant_id=OTHER_TENANT) is None

        listed, total = admin_ops.search_traces(
            tenant_id=TENANT,
            agent_id=None,
            hours=None,
            limit=10,
            offset=0,
        )
        assert total == 1
        assert "control_evidence" not in listed[0]
        session_rows = admin_ops.get_session_traces(session_id="session-a", tenant_id=TENANT)
        assert len(session_rows) == 1
        assert "control_evidence" not in session_rows[0]

        legacy = _terminal_trace()
        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=legacy))
        legacy_detail = admin_ops.get_trace_details(_trace_id(legacy), tenant_id=TENANT)
        assert legacy_detail is not None
        assert "control_evidence" not in legacy_detail

        with sqlite_store.get_sqlite_connection() as db:
            _ = db.execute(
                "UPDATE execution_traces SET control_evidence = '{}' WHERE id = ?",
                (trace_id,),
            )
            db.commit()
        omitted = admin_ops.get_trace_details(trace_id, tenant_id=TENANT)
        assert omitted is not None
        assert _brain_reads(omitted) == []

    def test_terminal_plan_lineage_is_preserved_in_durable_trace_metadata(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

        row = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER))[0]
        assert row["metadata"] == {
            "project_id": "project-a",
            "registration_hash": None,
            "plan_id": "plan-2",
            "plan_revision": 2,
            "parent_plan_id": "plan-1",
            "parent_plan_revision": 1,
            "replan_ref": "44444444-4444-4444-8444-444444444444",
        }

    def test_payload_validation_preserves_router_digest_input(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        terminal = _terminal_trace()
        validated = LogTracePayload.model_validate({"terminal_trace": terminal})
        assert validated.terminal_trace is not None
        terminal_wire = validated.terminal_trace.model_dump(mode="json", exclude_unset=True)

        receipt = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal_wire))

        assert receipt["digest"] == terminal["digest"]
        assert "registration_hash" not in terminal_wire

    def test_terminal_finalization_rejects_conflicting_digest_without_overwrite(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        terminal = _terminal_trace()
        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        conflicting = dict(terminal)
        conflicting["agent_id"] = "different-agent"
        _redigest(conflicting)

        with pytest.raises(BrainValidationError, match="conflicting terminal trace"):
            run(sqlite_store.finalize_execution_trace(terminal_trace=conflicting))
        rows = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER))
        assert rows[0]["agent_id"] == "router-agent"

    def test_terminal_trace_is_tenant_scoped(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        terminal = _terminal_trace(tenant_id=TENANT)
        _ = run(sqlite_store.finalize_execution_trace(terminal_trace=terminal))
        assert run(sqlite_store.get_traces(tenant_id=OTHER_TENANT, user_id=OWNER)) == []
        assert run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OTHER_USER)) == []
        assert len(run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER))) == 1
        assert (
            len(
                run(
                    sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER, session_id="session-a")
                )
            )
            == 1
        )

    def test_execution_trace_retention_is_age_and_tenant_scoped(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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
        remaining = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER))
        assert [row["id"] for row in remaining] == [recent["trace_id"]]
        assert len(run(sqlite_store.get_traces(tenant_id=OTHER_TENANT, user_id=OWNER))) == 1

    def test_get_traces_blank_mismatched_and_unbound_fail_closed(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        bound = run(
            sqlite_store.log_trace(
                tenant_id=TENANT, agent_id="bound", session_id="s1", user_id=OWNER
            )
        )
        unbound = run(sqlite_store.log_trace(tenant_id=TENANT, agent_id="unbound", session_id="s1"))
        other = run(
            sqlite_store.log_trace(
                tenant_id=TENANT, agent_id="other", session_id="s1", user_id=OTHER_USER
            )
        )

        with pytest.raises(BrainValidationError, match="user binding denied"):
            run(sqlite_store.get_traces(tenant_id=TENANT, user_id=""))
        with pytest.raises(BrainValidationError, match="user binding denied"):
            run(sqlite_store.get_traces(tenant_id=TENANT, user_id="   "))

        owner_rows = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OWNER, session_id="s1"))
        other_rows = run(sqlite_store.get_traces(tenant_id=TENANT, user_id=OTHER_USER, limit=20))
        assert [row["id"] for row in owner_rows] == [bound]
        assert [row["id"] for row in other_rows] == [other]
        assert unbound not in {str(row["id"]) for row in owner_rows + other_rows}

    def test_get_traces_payload_rejects_unbounded_limits(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        _ = (sqlite_store, run)
        base = {"tenant_id": TENANT, "user_id": OWNER}
        with pytest.raises(ValidationError, match="user_id"):
            GetTracesPayload.model_validate({"tenant_id": TENANT})
        for limit in (0, -1, GET_TRACES_MAX_LIMIT + 1):
            with pytest.raises(ValidationError, match="limit"):
                GetTracesPayload.model_validate({**base, "limit": limit})
        assert GetTracesPayload.model_validate({**base, "limit": 20}).limit == 20
        assert (
            GetTracesPayload.model_validate({**base, "limit": GET_TRACES_MAX_LIMIT}).limit
            == GET_TRACES_MAX_LIMIT
        )

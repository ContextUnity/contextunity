"""Tests for the bounded BrainAdminClient read methods.

Uses a fake _call stub (monkeypatched) — no live Brain required.
Covers Conversation History, filters, sessions, cells, and analytics.
"""

from __future__ import annotations

import pytest

# ── helpers ──────────────────────────────────────────────────────────────────


def _make_async_call(payload: dict):
    """Return an async callable that resolves to *payload*."""

    async def _fake_call(rpc_name: str, rpc_payload: dict):  # noqa: ARG001
        return payload

    return _fake_call


# ── per-method unwrap tests ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_debug_case_returns_closed_model() -> None:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    payload = {
        "case": {
            "case_id": "11111111-1111-4111-8111-111111111111",
            "tenant_id": "acme",
            "fingerprint_version": "contextunity.udb-fingerprint/v1",
            "fingerprint": "a" * 64,
            "fault_class": "upstream_fault",
            "operation_kind": "brain_search",
            "policy_version": "contextunity.error-evidence/v1",
            "comparison_key": {
                "tenant_id": "acme",
                "operation_kind": "brain_search",
                "subject_ref": "brain:search",
                "effect_ref": None,
                "capability_class": "brain:search",
            },
            "state": "open",
            "fault_count": 1,
            "success_count": 0,
            "q_error": 2 / 3,
            "case_revision": 1,
            "first_occurred_at": "2026-07-16T12:00:00Z",
            "last_occurred_at": "2026-07-16T12:00:00Z",
            "resolved_at": None,
        }
    }
    captured: dict[str, object] = {}

    async def _call(rpc_name: str, rpc_payload: dict) -> dict:
        captured["rpc_name"] = rpc_name
        captured["payload"] = rpc_payload
        return payload

    client = BrainAdminClient.__new__(BrainAdminClient)
    client._call = _call

    case = await client.get_debug_case(
        tenant_id="acme",
        case_id="11111111-1111-4111-8111-111111111111",
    )

    assert case.tenant_id == "acme"
    assert case.fault_count == 1
    assert captured == {
        "rpc_name": "GetDebugCase",
        "payload": {"tenant_id": "acme", "case_id": "11111111-1111-4111-8111-111111111111"},
    }


@pytest.mark.asyncio
async def test_query_debug_cases_and_detail_use_bounded_typed_contracts() -> None:
    from contextunity.core.udb import DebugCaseQuery

    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    case_payload = {
        "case_id": "11111111-1111-4111-8111-111111111111",
        "tenant_id": "acme",
        "fingerprint_version": "contextunity.udb-fingerprint/v1",
        "fingerprint": "a" * 64,
        "fault_class": "upstream_fault",
        "operation_kind": "brain_search",
        "policy_version": "contextunity.error-evidence/v1",
        "comparison_key": {
            "tenant_id": "acme",
            "operation_kind": "brain_search",
            "subject_ref": "brain:search",
            "effect_ref": None,
            "capability_class": "brain:search",
        },
        "state": "open",
        "fault_count": 2,
        "success_count": 1,
        "q_error": 0.6,
        "case_revision": 3,
        "first_occurred_at": "2026-07-16T12:00:00Z",
        "last_occurred_at": "2026-07-16T12:01:00Z",
        "resolved_at": None,
    }
    trace_id = "22222222-2222-4222-8222-222222222222"
    detail_payload = {
        "case": case_payload,
        "occurrences": [
            {
                "occurrence_id": "33333333-3333-4333-8333-333333333333",
                "fault_code": "brain.search.unavailable",
                "trace_id": trace_id,
                "graph_run_id": None,
                "node_id": None,
                "step_id": None,
                "occurred_at": "2026-07-16T12:00:00Z",
            }
        ],
        "mitigations": [],
        "recoveries": [],
        "transitions": [],
    }
    calls: list[tuple[str, dict]] = []

    async def _stream(rpc_name: str, payload: dict) -> list[dict]:
        calls.append((rpc_name, payload))
        return [{"case": case_payload}]

    async def _call(rpc_name: str, payload: dict) -> dict:
        calls.append((rpc_name, payload))
        return {"detail": detail_payload}

    client = BrainAdminClient.__new__(BrainAdminClient)
    client._stream = _stream
    client._call = _call
    query = DebugCaseQuery(trace_id=trace_id, limit=5)

    cases = await client.query_debug_cases(tenant_id="acme", query=query)
    recurring = await client.query_recurring_faults(tenant_id="acme", query=query)
    detail = await client.get_debug_case_detail(
        tenant_id="acme",
        case_id=case_payload["case_id"],
        history_limit=7,
    )

    assert cases[0].case_id == recurring[0].case_id
    assert detail.occurrences[0].trace_id is not None
    assert calls == [
        (
            "QueryDebugCases",
            {"tenant_id": "acme", "query": query.model_dump(mode="json")},
        ),
        (
            "QueryRecurringFaults",
            {"tenant_id": "acme", "query": query.model_dump(mode="json")},
        ),
        (
            "GetDebugCase",
            {
                "tenant_id": "acme",
                "case_id": case_payload["case_id"],
                "include_history": True,
                "history_limit": 7,
            },
        ),
    ]


@pytest.mark.asyncio
async def test_trace_search_rejects_service_and_forwards_canonical_status() -> None:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    captured: list[tuple[str, dict]] = []

    async def _call(rpc_name: str, payload: dict) -> dict:
        captured.append((rpc_name, payload))
        return {"traces": [], "total": 0}

    client = BrainAdminClient.__new__(BrainAdminClient)
    client._call = _call
    with pytest.raises(ValueError, match="service filter is unsupported"):
        await client.admin_search_traces(tenant_id="acme", service="router")
    with pytest.raises(ValueError, match="terminal Trace status"):
        await client.admin_search_traces(tenant_id="acme", status="unknown")
    with pytest.raises(ValueError, match="terminal Trace status"):
        await client.admin_search_traces(tenant_id="acme", status="")
    await client.admin_search_traces(tenant_id="acme", status="succeeded")
    assert captured == [
        (
            "AdminSearchTraces",
            {
                "limit": 100,
                "offset": 0,
                "tenant_id": "acme",
                "status": "succeeded",
            },
        )
    ]


class TestGetFilterOptions:
    @pytest.fixture(autouse=True)
    def _patch(self, monkeypatch):

        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client.create_channel",
            lambda host, config=None: _MockChannel(),
        )
        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client.BrainServiceStub",
            lambda ch: None,
        )

    @pytest.mark.asyncio
    async def test_returns_filter_options_dict(self, monkeypatch):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        canned = {
            "filter_options": {
                "agent_ids": ["agent-1"],
                "tenant_ids": ["sample_project"],
                "graph_names": ["my_graph"],
                "user_ids": ["u1"],
            }
        }
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call(canned)
        result = await client.get_filter_options(tenant_id="sample_project")
        assert result["agent_ids"] == ["agent-1"]
        assert result["tenant_ids"] == ["sample_project"]
        assert result["graph_names"] == ["my_graph"]
        assert result["user_ids"] == ["u1"]

    @pytest.mark.asyncio
    async def test_missing_key_returns_empty_dict(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call({})
        result = await client.get_filter_options()
        assert result == {}


class TestGetSessionTraces:
    @pytest.mark.asyncio
    async def test_returns_list_of_traces(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        canned = {
            "traces": [
                {"id": "t1", "session_id": "sess-1", "tenant_id": "sample_project"},
                {"id": "t2", "session_id": "sess-1", "tenant_id": "sample_project"},
            ]
        }
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call(canned)
        result = await client.get_session_traces("sess-1", tenant_id="sample_project")
        assert len(result) == 2
        assert result[0]["id"] == "t1"

    @pytest.mark.asyncio
    async def test_missing_traces_returns_empty_list(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call({})
        result = await client.get_session_traces("sess-x")
        assert result == []


class TestQueryConversationHistory:
    @pytest.mark.asyncio
    async def test_returns_strict_canonical_records(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        record = {
            "record_id": "11111111-1111-4111-8111-111111111111",
            "tenant_id": "sample_project",
            "user_id": "u1",
            "session_id": None,
            "role": "user",
            "kind": "message",
            "content": "hello",
            "content_hash": "sha256:" + "a" * 64,
            "source_hash": "sha256:" + "b" * 64,
            "graph_run_id": None,
            "created_at": "2026-01-01T00:00:00Z",
            "metadata_version": 1,
            "idempotency_key": "test:1",
            "metadata": {},
        }
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._stream = _make_async_call([record])
        result = await client.query_conversation_history(
            tenant_id="sample_project", projection="recent", user_id="u1"
        )
        assert result[0]["record_id"] == record["record_id"]


class TestGetKnowledgeNodes:
    @pytest.mark.asyncio
    async def test_returns_list_of_nodes(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        canned = {
            "nodes": [
                {
                    "id": "n1",
                    "cell_kind": "concept",
                    "title": "Test",
                    "tenant_id": "sample_project",
                }
            ]
        }
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call(canned)
        result = await client.get_cells(tenant_id="sample_project", kind="concept")
        assert len(result) == 1
        assert result[0]["id"] == "n1"

    @pytest.mark.asyncio
    async def test_missing_nodes_returns_empty_list(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call({})
        result = await client.get_cells()
        assert result == []


class TestGetAnalyticsSummary:
    @pytest.mark.asyncio
    async def test_returns_analytics_dict(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        analytics_payload = {
            "total_traces": 100,
            "traces_24h": 20,
            "traces_1h": 5,
            "avg_timing_ms": 250,
            "p95_timing_ms": 800,
            "total_input_tokens": 50000,
            "total_output_tokens": 30000,
            "total_tokens": 80000,
            "tokens_24h_in": 5000,
            "tokens_24h_out": 3000,
            "tokens_24h_total": 8000,
            "unique_sessions": 15,
            "unique_users": 8,
            "tool_usage": {"search": 40, "write": 20},
            "traces_per_hour": [{"hour": "14:00", "count": 5}],
            "security_event_count": 2,
            "total_cost": 1.23,
            "cost_24h_total": 0.15,
        }
        canned = {"analytics": analytics_payload}
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call(canned)
        result = await client.get_analytics_summary(tenant_id="sample_project", hours=48)
        assert result["total_traces"] == 100
        assert result["traces_24h"] == 20
        assert result["total_tokens"] == 80000
        assert result["tool_usage"]["search"] == 40
        assert result["traces_per_hour"][0]["hour"] == "14:00"
        assert result["total_cost"] == pytest.approx(1.23)

    @pytest.mark.asyncio
    async def test_missing_analytics_returns_empty_dict(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call({})
        result = await client.get_analytics_summary()
        assert result == {}


# ── minimal mock channel (only used to construct BrainAdminClient normally) ──


class _MockChannel:
    async def close(self):
        pass

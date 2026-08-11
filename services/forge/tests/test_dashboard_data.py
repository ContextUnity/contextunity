"""Tests for dashboard page builders with injected fakes (WS-5).

Uses a FakeBrainAdminClient and a real AgentStore on tmp_path to verify
that builders correctly map API responses to template context keys.
"""

from __future__ import annotations

from pathlib import Path

from contextunity.forge.dashboard.pages.builders import (
    agent_detail_context,
    agent_hierarchy_context,
    agents_list_context,
    chart_data_payload,
    index_context,
    memory_stats_context,
    trace_detail_context,
    traces_search_context,
)
from contextunity.forge.store.agents import AgentRecord, AgentStore

# ---------------------------------------------------------------------------
# Fake Brain client
# ---------------------------------------------------------------------------


class FakeBrainAdminClient:
    """Minimal in-memory fake for BrainAdminClient."""

    def __init__(
        self,
        *,
        analytics: dict | None = None,
        memory: dict | None = None,
        traces: list[dict] | None = None,
        traces_total: int = 0,
        trace_detail: dict | None = None,
        raise_on: str | None = None,
    ) -> None:
        self._analytics = analytics or {
            "total_traces": 42,
            "traces_24h": 0,
            "traces_1h": 0,
            "avg_timing_ms": 123,
            "p95_timing_ms": 0,
            "total_tokens": 1500,
            "tokens_24h_total": 1500,
            "unique_sessions": 7,
            "unique_users": 3,
            "security_event_count": 0,
            "total_cost": 0.0,
            "cost_24h_total": 0.0,
            "tool_usage": {},
            "traces_per_hour": [],
        }
        self._memory = memory or {
            "conversation_records": {"count": 10},
            "cells": {"count": 20},
        }
        self._traces = (
            traces
            if traces is not None
            else [
                {"id": "t1", "tenant_id": "ns1"},
                {"id": "t2", "tenant_id": "ns2"},
            ]
        )
        self._traces_total = traces_total or len(self._traces)
        self._trace_detail = trace_detail
        self.trace_detail_tenant_ids: list[str | None] = []
        self._raise_on = raise_on

    def _maybe_raise(self, method: str) -> None:
        if self._raise_on == method:
            raise RuntimeError(f"Fake error on {method}")

    async def admin_get_system_analytics(self, **_: object) -> dict:
        self._maybe_raise("admin_get_system_analytics")
        return self._analytics

    async def admin_get_memory_layer_stats(self, **_: object) -> dict:
        self._maybe_raise("admin_get_memory_layer_stats")
        return self._memory

    async def admin_search_traces(self, **_: object) -> dict:
        self._maybe_raise("admin_search_traces")
        return {"traces": self._traces, "total": self._traces_total}

    async def admin_get_trace_details(
        self, trace_id: str, *, tenant_id: str | None = None
    ) -> dict | None:
        self._maybe_raise("admin_get_trace_details")
        self.trace_detail_tenant_ids.append(tenant_id)
        return self._trace_detail

    async def get_analytics_summary(self, **_: object) -> dict:
        self._maybe_raise("get_analytics_summary")
        return self._analytics

    async def get_filter_options(self, **_: object) -> dict:
        return {}

    async def get_session_traces(self, session_id: str, **_: object) -> list[dict]:
        return []

    async def query_conversation_history(self, **_: object) -> list[dict]:
        return []

    async def get_cells(self, **_: object) -> list[dict]:
        return []

    async def close(self) -> None:
        pass

    async def __aenter__(self) -> "FakeBrainAdminClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_store(tmp_path: Path) -> AgentStore:
    return AgentStore(tmp_path / "agents.db")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_index_maps_real_data(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    store.upsert(AgentRecord(agent_id="a1", agent_name="A1", agent_type="w", status="active"))
    store.upsert(AgentRecord(agent_id="a2", agent_name="A2", agent_type="w", status="paused"))

    fake = FakeBrainAdminClient()
    ctx = await index_context(client=fake, store=store)

    assert ctx["total_agents"] == 2
    assert ctx["active_agents"] == 1
    assert ctx["total_traces"] == 42
    assert ctx["avg_timing_ms"] == 123
    assert ctx["unique_sessions"] == 7
    assert ctx["unique_users"] == 3
    assert ctx["total_tokens"] == 1500
    assert ctx["tokens_24h_total"] == 1500
    assert ctx["total_conversation_records"] == 10
    assert ctx["total_cells"] == 20
    store.close()


async def test_index_scopes_analytics_to_requested_tenant(tmp_path: Path) -> None:
    """The index page's ?tenant_id= query param must reach both admin RPCs —
    a sibling page (traces) already honors it; the index page must too."""
    store = _make_store(tmp_path)

    class _SpyBrainAdminClient(FakeBrainAdminClient):
        def __init__(self) -> None:
            super().__init__()
            self.seen_tenant_ids: list[object] = []

        async def get_analytics_summary(self, **kwargs: object) -> dict:
            self.seen_tenant_ids.append(kwargs.get("tenant_id"))
            return await super().get_analytics_summary(**kwargs)

        async def admin_get_memory_layer_stats(self, **kwargs: object) -> dict:
            self.seen_tenant_ids.append(kwargs.get("tenant_id"))
            return await super().admin_get_memory_layer_stats(**kwargs)

    spy = _SpyBrainAdminClient()
    ctx = await index_context(tenant_id="acme", client=spy, store=store)

    assert ctx["tenant_id"] == "acme"
    assert spy.seen_tenant_ids == ["acme", "acme"]
    store.close()


async def test_index_omits_tenant_filter_when_none_requested(tmp_path: Path) -> None:
    store = _make_store(tmp_path)

    class _SpyBrainAdminClient(FakeBrainAdminClient):
        def __init__(self) -> None:
            super().__init__()
            self.seen_tenant_ids: list[object] = []

        async def get_analytics_summary(self, **kwargs: object) -> dict:
            self.seen_tenant_ids.append(kwargs.get("tenant_id"))
            return await super().get_analytics_summary(**kwargs)

    spy = _SpyBrainAdminClient()
    ctx = await index_context(client=spy, store=store)

    assert ctx["tenant_id"] == ""
    assert spy.seen_tenant_ids == [None]
    store.close()


async def test_index_agent_counts_scope_to_tenant(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    store.upsert(AgentRecord(agent_id="t1-a", agent_name="A", agent_type="w", tenant_id="t1"))
    store.upsert(
        AgentRecord(
            agent_id="t1-b",
            agent_name="B",
            agent_type="w",
            status="paused",
            tenant_id="t1",
        )
    )
    store.upsert(AgentRecord(agent_id="t2-a", agent_name="C", agent_type="w", tenant_id="t2"))

    ctx = await index_context(tenant_id="t1", client=FakeBrainAdminClient(), store=store)

    assert ctx["total_agents"] == 2
    assert ctx["active_agents"] == 1
    store.close()


async def test_agents_list_scopes_store_to_tenant(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    store.upsert(AgentRecord(agent_id="b1", agent_name="B1", agent_type="w", tenant_id="t1"))
    store.upsert(AgentRecord(agent_id="b2", agent_name="B2", agent_type="w", tenant_id="t2"))

    ctx = await agents_list_context(tenant_id="t1", store=store)

    assert [agent.tenant_id for agent in ctx["agents"]] == ["t1"]
    assert ctx["tenants"] == ["t1"]
    store.close()


async def test_agents_list_uses_store(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    store.upsert(AgentRecord(agent_id="b1", agent_name="B1", agent_type="w", tenant_id="t1"))
    store.upsert(AgentRecord(agent_id="b2", agent_name="B2", agent_type="w", tenant_id="t1"))
    store.upsert(AgentRecord(agent_id="b3", agent_name="B3", agent_type="w", tenant_id="t2"))

    ctx = await agents_list_context(store=store)

    assert len(ctx["agents"]) == 3
    assert sorted(ctx["tenants"]) == ["t1", "t2"]
    store.close()


async def test_traces_search_maps_client() -> None:
    fake = FakeBrainAdminClient(
        traces=[{"id": "x1"}, {"id": "x2"}, {"id": "x3"}],
        traces_total=3,
    )
    ctx = await traces_search_context(client=fake)

    assert len(ctx["traces"]) == 3
    assert ctx["total_traces"] == 3


async def test_trace_detail_maps_client() -> None:
    trace_dict = {"id": "tr99", "tenant_id": "ns3", "token_usage": {}}
    fake = FakeBrainAdminClient(trace_detail=trace_dict)
    ctx = await trace_detail_context("tr99", client=fake)

    # builder enriches the trace dict in-place, so compare by identity/id
    assert ctx["trace"] is not None
    assert ctx["trace"]["id"] == "tr99"


async def test_trace_detail_passes_tenant_scope_to_client() -> None:
    fake = FakeBrainAdminClient(trace_detail={"id": "tr99", "tenant_id": "acme", "token_usage": {}})

    ctx = await trace_detail_context("tr99", tenant_id="acme", client=fake)

    assert ctx["trace"] is not None
    assert fake.trace_detail_tenant_ids == ["acme"]


async def test_trace_detail_none_when_not_found() -> None:
    fake = FakeBrainAdminClient(trace_detail=None)
    ctx = await trace_detail_context("missing", client=fake)

    assert ctx["trace"] is None


async def test_memory_stats_maps_client() -> None:
    memory = {"conversation_records": {"count": 55}, "cells": {"count": 99}}
    fake = FakeBrainAdminClient(memory=memory)
    ctx = await memory_stats_context(client=fake)

    # builder builds structured layer_stats from memory counts
    assert ctx["layer_stats"]["conversation_history"]["total_items"] == 55
    assert ctx["layer_stats"]["knowledge"]["total_items"] == 99


async def test_agent_detail_maps_traces(tmp_path: Path) -> None:
    fake = FakeBrainAdminClient(
        traces=[
            {
                "id": "trace-abc-1234567890",
                "agent_id": "42",
                "created_at": "2026-06-11T10:00:00Z",
                "tool_calls": [],
                "token_usage": {"total_tokens": 100},
                "timing_ms": 500,
            },
            {
                "id": "other-trace",
                "agent_id": "router:other",
                "created_at": "2026-06-11T09:00:00Z",
                "tool_calls": [{"status": "error"}],
                "token_usage": {},
            },
        ],
    )
    store = _make_store(tmp_path)
    store.upsert(
        AgentRecord(
            agent_id="42",
            agent_name="Route Agent",
            agent_type="worker",
            error_count=0,
        )
    )
    ctx = await agent_detail_context("42", store=store, client=fake)
    assert ctx["agent"] is not None
    assert ctx["stats"]["total"] == 1
    assert ctx["stats"]["total_tokens"] == 100
    assert len(ctx["executions"]) == 1
    assert ctx["executions"][0]["status"] == "completed"
    store.close()


async def test_agent_hierarchy_maps_traces() -> None:
    fake = FakeBrainAdminClient(
        traces=[
            {
                "id": "trace-root",
                "session_id": "sess-1",
                "agent_id": "router:parent",
                "metadata": {},
            },
            {
                "id": "trace-child",
                "session_id": "sess-1",
                "agent_id": "router:child",
                "metadata": {"provenance": ["router:parent", "router:child"]},
            },
        ],
    )
    ctx = await agent_hierarchy_context("sess-1", client=fake)
    assert ctx["total_events"] == 2
    hierarchy = ctx["hierarchy"]
    assert isinstance(hierarchy, dict)
    assert len(hierarchy.get("tree", [])) >= 1


async def test_chart_data_maps_analytics() -> None:
    fake = FakeBrainAdminClient(
        analytics={
            "traces_per_hour": [
                {"hour": "10:00", "count": 3},
                {"hour": "11:00", "count": 5},
            ],
        },
    )
    payload = await chart_data_payload(client=fake)
    assert payload["labels"] == ["10:00", "11:00"]
    assert payload["completed"] == [3, 5]
    assert payload["failed"] == [0, 0]


async def test_memory_and_chart_data_scope_admin_calls_to_tenant() -> None:
    class _SpyBrainAdminClient(FakeBrainAdminClient):
        def __init__(self) -> None:
            super().__init__()
            self.seen_tenant_ids: list[object] = []

        async def admin_get_memory_layer_stats(self, **kwargs: object) -> dict:
            self.seen_tenant_ids.append(kwargs.get("tenant_id"))
            return await super().admin_get_memory_layer_stats(**kwargs)

        async def get_cells(self, **kwargs: object) -> list[dict]:
            self.seen_tenant_ids.append(kwargs.get("tenant_id"))
            return await super().get_cells(**kwargs)

        async def get_analytics_summary(self, **kwargs: object) -> dict:
            self.seen_tenant_ids.append(kwargs.get("tenant_id"))
            return await super().get_analytics_summary(**kwargs)

    memory_client = _SpyBrainAdminClient()
    memory = await memory_stats_context(tenant_id="acme", client=memory_client)
    assert memory["tenant_id"] == "acme"
    assert memory_client.seen_tenant_ids == ["acme", "acme"]

    chart_client = _SpyBrainAdminClient()
    _ = await chart_data_payload(tenant_id="acme", client=chart_client)
    assert chart_client.seen_tenant_ids == ["acme"]


async def test_builder_falls_back_on_client_error() -> None:
    """A client that raises must leave stub values intact and not propagate."""
    fake = FakeBrainAdminClient(raise_on="admin_search_traces")
    ctx = await traces_search_context(client=fake)

    # Stub defaults must be preserved
    assert ctx["traces"] == []
    assert ctx["total_traces"] == 0

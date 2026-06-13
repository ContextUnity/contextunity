"""Tests for wired dashboard page builders (WS-5 extension).

Uses a FakeBrainAdminClient exposing ALL new RPC methods.
Verifies that each newly-wired builder correctly maps API responses to
template context keys.  Also verifies that test_dashboard_render.py
continues to work — no Brain, no exceptions.
"""

from __future__ import annotations

import json
from pathlib import Path

from contextunity.forge.dashboard.pages.builders import (
    event_detail_context,
    events_search_context,
    index_context,
    memory_events_context,
    memory_stats_context,
    trace_detail_context,
    traces_search_context,
)
from contextunity.forge.store.agents import AgentRecord, AgentStore

# ---------------------------------------------------------------------------
# FakeBrainAdminClient — exposes ALL methods used by wired builders
# ---------------------------------------------------------------------------


class FakeBrainAdminClient:
    """Full in-memory fake for BrainAdminClient with all WS-5 RPCs."""

    def __init__(
        self,
        *,
        analytics: dict | None = None,
        memory: dict | None = None,
        traces: list[dict] | None = None,
        traces_total: int = 0,
        trace_detail: dict | None = None,
        filter_options: dict | None = None,
        related_episodes: list[dict] | None = None,
        session_traces: list[dict] | None = None,
        episodes: dict | None = None,
        knowledge_nodes: list[dict] | None = None,
        raise_on: str | None = None,
    ) -> None:
        self._analytics = analytics or {
            "total_traces": 42,
            "traces_24h": 15,
            "traces_1h": 3,
            "avg_timing_ms": 123,
            "p95_timing_ms": 450,
            "total_tokens": 9000,
            "tokens_24h_total": 3000,
            "unique_sessions": 7,
            "unique_users": 3,
            "security_event_count": 2,
            "total_cost": 0.0123,
            "cost_24h_total": 0.0045,
            "tool_usage": {"search": 5, "execute": 3},
            "traces_per_hour": [{"hour": "2026-06-11T10:00:00", "count": 4}],
        }
        self._memory = memory or {
            "episodes": {"count": 10},
            "knowledge_nodes": {"count": 20},
        }
        self._traces = (
            traces
            if traces is not None
            else [
                {"id": "trace-aaa111", "agent_id": "svc:agent_x", "timing_ms": 500},
                {"id": "trace-bbb222", "agent_id": "svc:agent_y", "timing_ms": 40000},
            ]
        )
        self._traces_total = traces_total or len(self._traces)
        self._trace_detail = trace_detail
        self._filter_options = filter_options or {
            "agent_ids": ["agent_x", "agent_y"],
            "tenant_ids": ["ns1", "ns2"],
            "graph_names": ["graph_a"],
            "user_ids": ["user1"],
        }
        self._related_episodes = (
            related_episodes
            if related_episodes is not None
            else [
                {
                    "id": "ep-001",
                    "user_id": "user1",
                    "session_id": "sess-1",
                    "tenant_id": "ns1",
                    "created_at": "2026-06-11T10:00:00",
                    "content": "episode content",
                    "metadata": {"event_type": "tool_call", "tool_calls": []},
                }
            ]
        )
        self._session_traces = (
            session_traces
            if session_traces is not None
            else [
                {"id": "trace-sess-1", "session_id": "sess-1"},
                {"id": "trace-sess-2", "session_id": "sess-1"},
            ]
        )
        self._episodes = episodes or {
            "events": [
                {
                    "id": "ev-001",
                    "user_id": "user1",
                    "session_id": "sess-1",
                    "tenant_id": "ns1",
                    "created_at": "2026-06-11T10:00:00",
                    "content": "tool call event",
                    "metadata": {"event_type": "tool_call", "trace_id": "trace-aaa111"},
                },
                {
                    "id": "ev-002",
                    "user_id": "user2",
                    "session_id": "sess-2",
                    "tenant_id": "ns1",
                    "created_at": "2026-06-11T09:00:00",
                    "content": "memory episode",
                    "metadata": {"event_type": "episode"},
                },
            ],
            "total": 2,
        }
        self._knowledge_nodes = (
            knowledge_nodes
            if knowledge_nodes is not None
            else [
                {"id": "kn-001", "kind": "fact", "content": "some fact"},
            ]
        )
        self._raise_on = raise_on

    def _maybe_raise(self, method: str) -> None:
        if self._raise_on == method:
            raise RuntimeError(f"Fake error on {method}")

    # --- Old RPCs (kept for backward compat with existing tests) ---

    async def admin_get_system_analytics(self, **_: object) -> dict:
        self._maybe_raise("admin_get_system_analytics")
        return self._analytics

    async def admin_get_memory_layer_stats(self, **_: object) -> dict:
        self._maybe_raise("admin_get_memory_layer_stats")
        return self._memory

    async def admin_search_traces(self, **_: object) -> dict:
        self._maybe_raise("admin_search_traces")
        return {"traces": self._traces, "total": self._traces_total}

    async def admin_get_trace_details(self, trace_id: str) -> dict | None:
        self._maybe_raise("admin_get_trace_details")
        return self._trace_detail

    # --- New RPCs ---

    async def get_analytics_summary(self, **_: object) -> dict:
        self._maybe_raise("get_analytics_summary")
        return self._analytics

    async def get_filter_options(self, **_: object) -> dict:
        self._maybe_raise("get_filter_options")
        return self._filter_options

    async def get_related_episodes(self, trace_id: str) -> list[dict]:
        self._maybe_raise("get_related_episodes")
        return self._related_episodes

    async def get_session_traces(self, session_id: str, **_: object) -> list[dict]:
        self._maybe_raise("get_session_traces")
        return self._session_traces

    async def search_episodes(self, **_: object) -> dict:
        self._maybe_raise("search_episodes")
        return self._episodes

    async def get_knowledge_nodes(self, **_: object) -> list[dict]:
        self._maybe_raise("get_knowledge_nodes")
        return self._knowledge_nodes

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
# index_context tests
# ---------------------------------------------------------------------------


async def test_index_analytics_keys_mapped(tmp_path: Path) -> None:
    """Analytics from get_analytics_summary flow into ctx correctly."""
    store = _make_store(tmp_path)
    store.upsert(AgentRecord(agent_id="a1", agent_name="A1", agent_type="w", status="active"))
    store.upsert(AgentRecord(agent_id="a2", agent_name="A2", agent_type="w", status="paused"))

    fake = FakeBrainAdminClient()
    ctx = await index_context(client=fake, store=store)

    # Agent counts from real store
    assert ctx["total_agents"] == 2
    assert ctx["active_agents"] == 1

    # Analytics mapping
    assert ctx["total_traces"] == 42
    assert ctx["traces_24h"] == 15
    assert ctx["traces_1h"] == 3
    assert ctx["avg_timing_ms"] == 123
    assert ctx["p95_timing_ms"] == 450
    assert ctx["total_tokens"] == 9000
    assert ctx["tokens_24h_total"] == 3000
    assert ctx["unique_sessions"] == 7
    assert ctx["unique_users"] == 3
    assert ctx["security_event_count"] == 2

    store.close()


async def test_index_cost_formatted(tmp_path: Path) -> None:
    """total_cost and cost_24h_total are formatted to 4 decimal places."""
    store = _make_store(tmp_path)
    fake = FakeBrainAdminClient()
    ctx = await index_context(client=fake, store=store)

    assert ctx["total_cost"] == "0.0123"
    assert ctx["cost_24h_total"] == "0.0045"

    store.close()


async def test_index_tool_usage_is_int_map(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    fake = FakeBrainAdminClient()
    ctx = await index_context(client=fake, store=store)

    assert ctx["tool_usage"] == {"search": 5, "execute": 3}
    assert all(isinstance(v, int) for v in ctx["tool_usage"].values())

    store.close()


async def test_index_traces_per_hour_json(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    fake = FakeBrainAdminClient()
    ctx = await index_context(client=fake, store=store)

    parsed = json.loads(ctx["traces_per_hour_json"])
    assert isinstance(parsed, list)
    assert len(parsed) == 1
    assert parsed[0]["count"] == 4

    store.close()


async def test_index_memory_counts(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    memory = {"episodes": {"count": 55}, "knowledge_nodes": {"count": 99}}
    fake = FakeBrainAdminClient(memory=memory)
    ctx = await index_context(client=fake, store=store)

    assert ctx["total_episodes"] == 55
    assert ctx["total_knowledge_nodes"] == 99

    store.close()


# ---------------------------------------------------------------------------
# traces_search_context tests
# ---------------------------------------------------------------------------


async def test_traces_search_enriched() -> None:
    """Each trace gets duration_class, short_id, and cost_usd after enrichment."""
    fake = FakeBrainAdminClient()
    ctx = await traces_search_context(client=fake)

    traces = ctx["traces"]
    assert len(traces) == 2

    t1 = next(t for t in traces if t["id"] == "trace-aaa111")
    assert "duration_class" in t1
    assert t1["duration_class"] == "cu-badge-emerald"  # 500ms
    assert t1["short_id"].endswith("…")
    assert "cost_usd" in t1

    t2 = next(t for t in traces if t["id"] == "trace-bbb222")
    assert t2["duration_class"] == "cu-badge-rose"  # 40000ms > 30000


async def test_traces_search_filter_dropdowns() -> None:
    """Filter dropdowns are populated from get_filter_options."""
    fake = FakeBrainAdminClient()
    ctx = await traces_search_context(client=fake)

    assert ctx["agent_ids"] == ["agent_x", "agent_y"]
    assert ctx["tenant_ids"] == ["ns1", "ns2"]
    assert ctx["graph_names"] == ["graph_a"]
    assert ctx["user_ids"] == ["user1"]


async def test_traces_search_total_is_enriched_count() -> None:
    """total_traces equals len(enriched traces), not the raw total from API."""
    fake = FakeBrainAdminClient()
    ctx = await traces_search_context(client=fake)

    assert ctx["total_traces"] == len(ctx["traces"])


async def test_traces_search_passes_time_range_hours_to_brain() -> None:
    """Server-side range filter maps to Brain admin_search_traces hours."""
    fake = FakeBrainAdminClient()
    captured: dict[str, object] = {}

    async def capture_admin_search_traces(**kwargs: object) -> dict:
        captured.update(kwargs)
        return await FakeBrainAdminClient.admin_search_traces(fake, **kwargs)

    fake.admin_search_traces = capture_admin_search_traces  # type: ignore[method-assign]

    ctx = await traces_search_context(client=fake, time_range="7d")
    assert ctx["time_range"] == "7d"
    assert captured.get("hours") == 24 * 7


# ---------------------------------------------------------------------------
# trace_detail_context tests
# ---------------------------------------------------------------------------


async def test_trace_detail_related_episodes_flow() -> None:
    """related_episodes from the fake appear in ctx after build_trace_detail_context."""
    trace_dict = {
        "id": "tr99",
        "tenant_id": "ns3",
        "session_id": "sess-abc",
        "timing_ms": 1000,
        "token_usage": {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.0},
        "metadata": {"model_key": "gpt-5-mini"},
    }
    fake = FakeBrainAdminClient(trace_detail=trace_dict)
    ctx = await trace_detail_context("tr99", client=fake)

    # related_episodes should be the 1 episode from fake
    assert len(ctx["related_episodes"]) == 1
    ep = ctx["related_episodes"][0]
    assert ep["id"] == "ep-001"
    # build_trace_detail_context should have enriched tool_names
    assert "tool_names" in ep


async def test_trace_detail_session_traces_flow() -> None:
    """session_traces from the fake appear in ctx (trace has session_id)."""
    trace_dict = {
        "id": "tr99",
        "tenant_id": "ns3",
        "session_id": "sess-abc",
        "timing_ms": 1000,
        "token_usage": {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.0},
        "metadata": {"model_key": "gpt-5-mini"},
    }
    fake = FakeBrainAdminClient(
        trace_detail=trace_dict,
        session_traces=[
            {"id": "tr99", "timing_ms": 1000, "created_at": "2026-06-11T10:00:00"},
            {"id": "trace-sess-2", "timing_ms": 500, "created_at": "2026-06-11T09:00:00"},
        ],
    )
    ctx = await trace_detail_context("tr99", client=fake)

    assert len(ctx["session_traces"]) == 2
    current = [t for t in ctx["session_traces"] if t.get("is_current")]
    assert len(current) == 1
    assert current[0]["id"] == "tr99"
    assert all(t["short_id"].endswith("…") for t in ctx["session_traces"])


async def test_trace_detail_none_when_not_found() -> None:
    fake = FakeBrainAdminClient(trace_detail=None)
    ctx = await trace_detail_context("missing", client=fake)

    assert ctx["trace"] is None
    # When trace is None no episodes/session_traces are fetched
    assert ctx["related_episodes"] == []
    assert ctx["session_traces"] == []


async def test_trace_detail_no_session_id_skips_session_fetch() -> None:
    """When trace has no session_id, get_session_traces is NOT called."""
    fetched = []

    class TrackingFake(FakeBrainAdminClient):
        async def get_session_traces(self, session_id: str, **kw: object) -> list[dict]:
            fetched.append(session_id)
            return await super().get_session_traces(session_id, **kw)

    trace_dict = {
        "id": "tr-nosess",
        "tenant_id": "ns1",
        # no session_id key at all
        "timing_ms": 200,
        "token_usage": {},
        "metadata": {},
    }
    fake = TrackingFake(trace_detail=trace_dict)
    ctx = await trace_detail_context("tr-nosess", client=fake)

    assert fetched == [], "get_session_traces should not be called without session_id"
    assert ctx["session_traces"] == []


# ---------------------------------------------------------------------------
# events_search_context tests
# ---------------------------------------------------------------------------


async def test_events_search_agent_vs_memory_split() -> None:
    """tool_call → agent_events; episode → memory_events."""
    fake = FakeBrainAdminClient()
    ctx = await events_search_context(client=fake)

    assert ctx["total_events"] == 2
    assert len(ctx["agent_events"]) == 1
    assert len(ctx["memory_events"]) == 1

    agent_ev = ctx["agent_events"][0]
    assert agent_ev["event_type"] == "tool_call"
    assert agent_ev["id"] == "ev-001"

    mem_ev = ctx["memory_events"][0]
    assert mem_ev["event_type"] == "episode"
    assert mem_ev["id"] == "ev-002"


async def test_events_search_item_fields() -> None:
    """Each event item has the expected keys."""
    fake = FakeBrainAdminClient()
    ctx = await events_search_context(client=fake)

    expected_keys = (
        "id",
        "event_type",
        "agent_id",
        "created_at",
        "content",
        "trace_id",
        "session_id",
    )
    for item in ctx["agent_events"] + ctx["memory_events"]:
        for key in expected_keys:
            assert key in item, f"Missing key {key!r} in event item"


# ---------------------------------------------------------------------------
# event_detail_context tests
# ---------------------------------------------------------------------------


async def test_event_detail_finds_matching_event() -> None:
    """Builder finds event by id among multiple episodes."""
    fake = FakeBrainAdminClient()
    ctx = await event_detail_context("ev-002", client=fake)

    assert ctx["event"] is not None
    assert ctx["event"]["id"] == "ev-002"
    assert ctx["event"]["event_type"] == "episode"
    assert ctx["event"]["agent_id"] == "user2"


async def test_event_detail_returns_none_for_missing_id() -> None:
    fake = FakeBrainAdminClient()
    ctx = await event_detail_context("nonexistent-id", client=fake)

    assert ctx["event"] is None
    assert ctx["event_id"] == "nonexistent-id"


async def test_event_detail_has_metadata_field() -> None:
    fake = FakeBrainAdminClient()
    ctx = await event_detail_context("ev-001", client=fake)

    assert ctx["event"] is not None
    assert isinstance(ctx["event"]["metadata"], dict)
    assert ctx["event"]["trace_id"] == "trace-aaa111"


# ---------------------------------------------------------------------------
# memory_stats_context tests
# ---------------------------------------------------------------------------


async def test_memory_stats_layer_stats_totals() -> None:
    memory = {"episodes": {"count": 77}, "knowledge_nodes": {"count": 33}}
    fake = FakeBrainAdminClient(memory=memory)
    ctx = await memory_stats_context(client=fake)

    assert ctx["layer_stats"]["episodic"]["total_items"] == 77
    assert ctx["layer_stats"]["knowledge"]["total_items"] == 33


async def test_memory_stats_knowledge_nodes() -> None:
    nodes = [{"id": "kn-1", "kind": "fact"}, {"id": "kn-2", "kind": "rule"}]
    fake = FakeBrainAdminClient(knowledge_nodes=nodes)
    ctx = await memory_stats_context(client=fake)

    assert len(ctx["knowledge_nodes"]) == 2
    assert ctx["knowledge_nodes"][0]["id"] == "kn-1"


async def test_memory_stats_recent_events_populated() -> None:
    fake = FakeBrainAdminClient()
    ctx = await memory_stats_context(client=fake)

    # search_episodes returns 2 events; both should appear in recent_events
    assert len(ctx["recent_events"]) == 2
    for ev in ctx["recent_events"]:
        for key in ("event_type", "user_id", "created_at", "content", "tenant_id"):
            assert key in ev, f"Missing key {key!r} in recent_event"


# ---------------------------------------------------------------------------
# memory_events_context tests
# ---------------------------------------------------------------------------


async def test_memory_events_list_from_fake() -> None:
    fake = FakeBrainAdminClient()
    ctx = await memory_events_context(client=fake)

    assert len(ctx["events"]) == 2
    ev = ctx["events"][0]
    for key in ("data_type", "user_id", "tenant_id", "created_at", "content"):
        assert key in ev, f"Missing key {key!r} in memory event"


async def test_memory_events_data_type_is_event_type() -> None:
    fake = FakeBrainAdminClient()
    ctx = await memory_events_context(client=fake)

    types = {e["data_type"] for e in ctx["events"]}
    assert "tool_call" in types
    assert "episode" in types


# ---------------------------------------------------------------------------
# Fallback / graceful-degradation tests
# ---------------------------------------------------------------------------


async def test_fallback_on_get_analytics_summary_error(tmp_path: Path) -> None:
    """When get_analytics_summary raises, index_context returns stub defaults."""
    store = _make_store(tmp_path)
    fake = FakeBrainAdminClient(raise_on="get_analytics_summary")
    ctx = await index_context(client=fake, store=store)

    assert ctx["total_traces"] == 0
    assert ctx["traces_per_hour_json"] == "[]"
    assert ctx["tool_usage"] == {}
    store.close()


async def test_fallback_on_admin_search_traces_error() -> None:
    """When admin_search_traces raises, traces_search_context returns stub defaults."""
    fake = FakeBrainAdminClient(raise_on="admin_search_traces")
    ctx = await traces_search_context(client=fake)

    assert ctx["traces"] == []
    assert ctx["total_traces"] == 0


async def test_fallback_on_search_episodes_error_events() -> None:
    """When search_episodes raises, events_search_context returns stub defaults."""
    fake = FakeBrainAdminClient(raise_on="search_episodes")
    ctx = await events_search_context(client=fake)

    assert ctx["agent_events"] == []
    assert ctx["memory_events"] == []
    assert ctx["total_events"] == 0


async def test_fallback_on_search_episodes_error_memory_stats() -> None:
    """When search_episodes raises in memory_stats_context, stub defaults hold."""
    fake = FakeBrainAdminClient(raise_on="search_episodes")
    ctx = await memory_stats_context(client=fake)

    assert ctx["layer_stats"] == {}
    assert ctx["knowledge_nodes"] == []
    assert ctx["recent_events"] == []


async def test_fallback_on_search_episodes_error_event_detail() -> None:
    """When search_episodes raises in event_detail_context, event is None."""
    fake = FakeBrainAdminClient(raise_on="search_episodes")
    ctx = await event_detail_context("ev-001", client=fake)

    assert ctx["event"] is None


async def test_fallback_on_admin_get_trace_details_error() -> None:
    """When admin_get_trace_details raises, trace_detail_context returns stub defaults."""
    fake = FakeBrainAdminClient(raise_on="admin_get_trace_details")
    ctx = await trace_detail_context("tr99", client=fake)

    assert ctx["trace"] is None
    assert ctx["related_episodes"] == []
    assert ctx["session_traces"] == []

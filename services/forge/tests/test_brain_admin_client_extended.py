"""Tests for the 6 new BrainAdminClient methods (WS-8 extension).

Uses a fake _call stub (monkeypatched) — no live Brain required.
Covers: get_filter_options, get_session_traces, get_related_episodes,
search_episodes, get_cells, get_analytics_summary.
"""

from __future__ import annotations

import pytest

# ── helpers ──────────────────────────────────────────────────────────────────


def _make_async_call(payload: dict):
    """Return an async callable that resolves to *payload*."""

    async def _fake_call(rpc_name: str, rpc_payload: dict):  # noqa: ARG001
        return payload

    return _fake_call


# ── public API surface ────────────────────────────────────────────────────────


def test_new_methods_present_on_client():
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    new_methods = (
        "get_filter_options",
        "get_session_traces",
        "get_related_episodes",
        "search_episodes",
        "get_cells",
        "get_analytics_summary",
    )
    for name in new_methods:
        assert hasattr(BrainAdminClient, name), f"BrainAdminClient missing method {name}"


# ── per-method unwrap tests ───────────────────────────────────────────────────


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


class TestGetRelatedEpisodes:
    @pytest.mark.asyncio
    async def test_returns_list_of_episodes(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        canned = {
            "episodes": [
                {"id": "ep1", "content": "hello", "tenant_id": "sample_project"},
            ]
        }
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call(canned)
        result = await client.get_related_episodes("trace-abc")
        assert len(result) == 1
        assert result[0]["id"] == "ep1"

    @pytest.mark.asyncio
    async def test_empty_episodes_returns_empty_list(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call({"episodes": []})
        result = await client.get_related_episodes("trace-missing")
        assert result == []

    @pytest.mark.asyncio
    async def test_missing_key_returns_empty_list(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call({})
        result = await client.get_related_episodes("trace-x")
        assert result == []


class TestSearchEpisodes:
    @pytest.mark.asyncio
    async def test_returns_events_and_total(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        canned = {
            "events": [{"id": "e1", "content": "foo"}],
            "total": 42,
        }
        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _make_async_call(canned)
        result = await client.search_episodes(tenant_id="sample_project", limit=10)
        assert result["total"] == 42
        assert len(result["events"]) == 1
        assert result["events"][0]["id"] == "e1"

    @pytest.mark.asyncio
    async def test_passes_optional_filters(self):
        """search_episodes correctly includes optional filter params in payload."""
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        captured: dict = {}

        async def _capture(rpc_name: str, payload: dict):
            captured.update(payload)
            return {"events": [], "total": 0}

        client = BrainAdminClient.__new__(BrainAdminClient)
        client._call = _capture
        await client.search_episodes(
            tenant_id="sample_project",
            user_id="u1",
            session_id="s1",
            hours=24,
            limit=50,
            offset=5,
        )
        assert captured["tenant_id"] == "sample_project"
        assert captured["user_id"] == "u1"
        assert captured["session_id"] == "s1"
        assert captured["hours"] == 24
        assert captured["limit"] == 50
        assert captured["offset"] == 5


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

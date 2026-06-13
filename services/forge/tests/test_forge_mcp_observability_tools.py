"""Smoke tests for Forge MCP observability tools (all 9 over existing RPCs)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.forge.mcp import server as mcp_server
from contextunity.forge.mcp.tools import observability

FAKE_TRACE: JsonDict = {"id": "trace-1", "agent_id": "agent-a"}
FAKE_ANALYTICS: JsonDict = {"total_traces": 1, "traces_24h": 1}
FAKE_PAYLOAD: ContextUnitPayload = {"traces": [FAKE_TRACE], "total": 1}


def _mock_client() -> MagicMock:
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.admin_search_traces = AsyncMock(return_value=FAKE_PAYLOAD)
    client.admin_get_trace_details = AsyncMock(return_value=FAKE_TRACE)
    client.list_tenants = AsyncMock(return_value=[{"id": "demo", "trace_count": 1}])
    client.get_filter_options = AsyncMock(
        return_value={"agent_ids": ["agent-a"], "tenant_ids": ["demo"]}
    )
    client.get_analytics_summary = AsyncMock(return_value=FAKE_ANALYTICS)
    client.admin_get_system_analytics = AsyncMock(return_value=FAKE_ANALYTICS)
    client.get_knowledge_nodes = AsyncMock(return_value=[{"id": "kn-1"}])
    client.admin_get_memory_layer_stats = AsyncMock(
        return_value={"episodes": {"count": 0}, "knowledge_nodes": {"count": 0}}
    )
    client.search_episodes = AsyncMock(return_value={"events": [], "total": 0})
    return client


@pytest.fixture
def mock_brain_admin_client() -> MagicMock:
    return _mock_client()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_fn", "client_method", "call_kwargs"),
    [
        (observability.search_traces, "admin_search_traces", {"tenant_id": "demo"}),
        (observability.get_trace_details, "admin_get_trace_details", {"trace_id": "trace-1"}),
        (observability.list_tenants, "list_tenants", {}),
        (observability.get_filter_options, "get_filter_options", {"tenant_id": "demo"}),
        (observability.get_analytics_summary, "get_analytics_summary", {"tenant_id": "demo"}),
        (observability.get_system_analytics, "admin_get_system_analytics", {"tenant_id": "demo"}),
        (observability.get_knowledge_nodes, "get_knowledge_nodes", {"tenant_id": "demo"}),
        (
            observability.get_memory_layer_stats,
            "admin_get_memory_layer_stats",
            {"tenant_id": "demo"},
        ),
        (observability.search_episodes, "search_episodes", {"tenant_id": "demo"}),
    ],
)
async def test_observability_tool_delegates_to_brain_admin_client(
    mock_brain_admin_client: MagicMock,
    tool_fn: object,
    client_method: str,
    call_kwargs: dict[str, object],
) -> None:
    with patch(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        return_value=mock_brain_admin_client,
    ):
        result = await tool_fn(**call_kwargs)  # type: ignore[operator]
    assert result is not None
    getattr(mock_brain_admin_client, client_method).assert_awaited()


@pytest.mark.asyncio
async def test_mcp_server_registers_nine_observability_tools() -> None:
    """Registered tool names match the unification pass inventory."""
    expected = {
        "search_traces",
        "get_trace_details",
        "list_tenants",
        "get_filter_options",
        "get_analytics_summary",
        "get_system_analytics",
        "get_knowledge_nodes",
        "get_memory_layer_stats",
        "search_episodes",
    }
    tools = await mcp_server.mcp.list_tools()
    registered = {tool.name for tool in tools}
    assert expected.issubset(registered)

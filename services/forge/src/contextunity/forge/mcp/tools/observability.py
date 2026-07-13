"""Forge MCP observability tools — Brain Admin RPC wrappers (WS-3).

Each tool maps 1:1 to a Brain Admin RPC and forwards the operator bearer via
``BrainAdminClient`` (``CU_FORGE_MCP_BEARER`` / bootstrap env).
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.types import ContextUnitPayload, JsonDict
from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

logger = get_contextunit_logger(__name__)


class _MemoryLayerCount(BaseModel):
    """A count returned by Brain's memory-layer admin RPC."""

    model_config = ConfigDict(extra="forbid")

    count: int = Field(ge=0)


class _MemoryLayerCells(_MemoryLayerCount):
    """Cell count grouped by its ingestion source."""

    by_source_type: dict[str, int] = Field(default_factory=dict)


class MemoryLayerStats(BaseModel):
    """Stable, non-recursive MCP schema for memory-layer statistics."""

    model_config = ConfigDict(extra="forbid")

    episodic_events: _MemoryLayerCount
    cells: _MemoryLayerCells
    embedding_jobs: dict[str, int] = Field(default_factory=dict)


async def search_traces(
    tenant_id: str | None = None,
    agent_id: str | None = None,
    hours: int | None = 24,
    limit: int = 100,
    offset: int = 0,
) -> ContextUnitPayload:
    """Search agent traces (AdminSearchTraces)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.admin_search_traces(
            tenant_id=tenant_id,
            agent_id=agent_id,
            hours=hours,
            limit=limit,
            offset=offset,
        )


async def get_trace_details(trace_id: str) -> JsonDict | None:
    """Get full trace details by ID (AdminGetTraceDetails)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.admin_get_trace_details(trace_id)


async def list_tenants() -> list[JsonDict]:
    """List tenants visible to the admin token (ListTenants)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.list_tenants()


async def get_filter_options(tenant_id: str | None = None) -> JsonDict:
    """Distinct filter values for admin UI dropdowns (AdminGetFilterOptions)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.get_filter_options(tenant_id=tenant_id)


async def get_analytics_summary(
    tenant_id: str | None = None,
    hours: int | None = 24,
) -> JsonDict:
    """Rich analytics summary (AdminGetAnalyticsSummary)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.get_analytics_summary(tenant_id=tenant_id, hours=hours)


async def get_system_analytics(
    tenant_id: str | None = None,
    hours: int | None = 24,
) -> JsonDict:
    """Cheap system analytics aggregates (AdminGetSystemAnalytics)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.admin_get_system_analytics(tenant_id=tenant_id, hours=hours)


async def get_cells(
    tenant_id: str | None = None,
    kind: str | None = None,
    limit: int = 50,
) -> list[JsonDict]:
    """List BrainCells (AdminGetCells)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.get_cells(tenant_id=tenant_id, kind=kind, limit=limit)


async def get_memory_layer_stats(tenant_id: str | None = None) -> MemoryLayerStats:
    """Memory layer statistics (AdminGetMemoryLayerStats)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        result = await client.admin_get_memory_layer_stats(tenant_id=tenant_id)
    return MemoryLayerStats.model_validate(result)


async def search_episodes(
    tenant_id: str | None = None,
    user_id: str | None = None,
    session_id: str | None = None,
    hours: int | None = 24,
    limit: int = 100,
    offset: int = 0,
) -> ContextUnitPayload:
    """Search episodic events (AdminSearchEpisodes)."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        return await client.search_episodes(
            tenant_id=tenant_id,
            user_id=user_id,
            session_id=session_id,
            hours=hours,
            limit=limit,
            offset=offset,
        )


def register(mcp: FastMCP) -> None:
    """Register observability tools on the Forge MCP server."""
    mcp.tool(name="search_traces", tags={"forge", "observability", "admin"})(search_traces)
    mcp.tool(name="get_trace_details", tags={"forge", "observability", "admin"})(get_trace_details)
    mcp.tool(name="list_tenants", tags={"forge", "observability", "admin"})(list_tenants)
    mcp.tool(
        name="get_filter_options",
        tags={"forge", "observability", "admin"},
    )(get_filter_options)
    mcp.tool(
        name="get_analytics_summary",
        tags={"forge", "observability", "admin"},
    )(get_analytics_summary)
    mcp.tool(
        name="get_system_analytics",
        tags={"forge", "observability", "admin"},
    )(get_system_analytics)
    mcp.tool(
        name="get_cells",
        tags={"forge", "observability", "admin"},
    )(get_cells)
    mcp.tool(
        name="get_memory_layer_stats",
        tags={"forge", "observability", "admin"},
    )(get_memory_layer_stats)
    mcp.tool(name="search_episodes", tags={"forge", "observability", "admin"})(search_episodes)
    logger.info("Registered 9 Forge MCP observability tools")


__all__ = [
    "get_analytics_summary",
    "get_filter_options",
    "get_cells",
    "get_memory_layer_stats",
    "get_system_analytics",
    "get_trace_details",
    "list_tenants",
    "MemoryLayerStats",
    "register",
    "search_episodes",
    "search_traces",
]

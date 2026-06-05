"""contextunity.view MCP Server — Brain-backed admin tools.
Runs as SSE alongside Django via AppConfig.ready().
Exposes tools that read directly from Brain gRPC (traces, episodes, stats).
SSE endpoint: http://localhost:8101/mcp/
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, NotRequired, TypedDict

from contextunity.core import get_contextunit_logger
from contextunity.core.config import get_env
from fastmcp import FastMCP


class SearchResult(TypedDict):
    """Represent and manage Search Result logic within the system."""

    content: str
    score: float
    metadata: NotRequired[dict[str, Any]]
    error: NotRequired[str]


logger = get_contextunit_logger(__name__)
MCP_PORT = int(get_env("MCP_PORT", "8301") or "8301")  # nosec

mcp = FastMCP(
    "contextview",
    instructions=(
        "ContextView Admin — ContextUnity Dashboard & Monitoring.\n\n"
        "## Available Tools\n\n"
        "### Traces (tag: traces)\n"
        "- `get_recent_traces` — Get recent execution traces from Brain\n"
        "- `get_trace_stats` — Get trace statistics\n\n"
        "### Memory (tag: memory)\n"
        "- `get_episode_stats` — Get episodic memory statistics\n"
        "- `get_recent_episodes` — Get recent episodes for a user\n\n"
        "### Agents (tag: agents)\n"
        "- `list_agents` — List registered agents from Django DB\n"
        "- `get_agent_detail` — Get agent details\n\n"
        "### Search (tag: search)\n"
        "- `brain_search` — Semantic search across Brain knowledge\n"
    ),
)


def _get_brain_client(tenant_id: str):
    """Create a BrainClient connected to the configured Brain endpoint."""
    from contextunity.core import BrainClient

    from contextunity.view.core.brain_token import get_brain_service_token

    return BrainClient(
        tenant_id=tenant_id,
        token=get_brain_service_token(allowed_tenants=(tenant_id,)),
    )


# ============================================================================
# Trace Tools
# ============================================================================


@mcp.tool(tags={"traces", "query"})
async def get_recent_traces(
    tenant_id: str = "default",
    agent_id: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Get recent execution traces from Brain.

    Args:
        tenant_id: Tenant identifier (default: "default")
        agent_id: Optional agent ID filter
        limit: Maximum number of traces (default: 20)

    Returns:
        List of traces with agent_id, graph_name, tool_calls, timing_ms, etc.
    """
    brain = _get_brain_client(tenant_id)
    try:
        traces = await brain.get_traces(
            tenant_id=tenant_id,
            agent_id=agent_id,
            limit=limit,
        )
        trace_dicts: list[dict[str, Any]] = [dict(t) for t in traces]
        for t in trace_dicts:
            if "tenant_id" not in t:
                t["tenant_id"] = tenant_id
        return trace_dicts
    except Exception as e:
        logger.error("get_recent_traces failed: %s", e)
        return [{"error": str(e)}]


@mcp.tool(tags={"traces", "query"})
async def get_trace_stats(tenant_id: str = "default") -> dict[str, Any]:
    """Get trace statistics — total count, agent breakdown.

    Args:
        tenant_id: Tenant identifier (default: "default")

    Returns:
        Dict with total traces, per-agent counts, average timing.
    """
    brain = _get_brain_client(tenant_id)
    try:
        traces = await brain.get_traces(tenant_id=tenant_id, limit=100)
        if not traces:
            return {"total": 0, "agents": {}, "avg_timing_ms": 0}

        agents: dict[str, int] = {}
        total_timing = 0
        for t in traces:
            aid = t.get("agent_id", "unknown")
            agents[aid] = agents.get(aid, 0) + 1
            total_timing += t.get("timing_ms", 0) or 0

        return {
            "total": len(traces),
            "agents": agents,
            "avg_timing_ms": total_timing // max(len(traces), 1),
        }
    except Exception as e:
        logger.error("get_trace_stats failed: %s", e)
        return {"error": str(e)}


# ============================================================================
# Memory Tools
# ============================================================================


@mcp.tool(tags={"memory", "query"})
async def get_episode_stats(tenant_id: str = "default") -> dict[str, Any]:
    """Get episodic memory statistics.

    Args:
        tenant_id: Tenant identifier (default: "default")

    Returns:
        Dict with total episodes, oldest, newest timestamps.
    """
    brain = _get_brain_client(tenant_id)
    try:
        # GetEpisodeStats RPC not in proto yet — derive from recent episodes
        episodes = await brain.get_recent_episodes(
            tenant_id=tenant_id,
            user_id="*",
            limit=100,
        )
        if not episodes:
            return {"total": 0, "oldest": None, "newest": None}
        timestamps = [e.get("created_at", "") for e in episodes if e.get("created_at")]
        return {
            "total": len(episodes),
            "oldest": min(timestamps) if timestamps else None,
            "newest": max(timestamps) if timestamps else None,
        }
    except Exception as e:
        logger.error("get_episode_stats failed: %s", e)
        return {"error": str(e)}


@mcp.tool(tags={"memory", "query"})
async def get_recent_episodes(
    tenant_id: str = "default",
    user_id: str = "*",
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Get recent episodes from Brain's episodic memory.

    Args:
        tenant_id: Tenant identifier (default: "default")
        user_id: User/agent ID (default: "*" for all)
        limit: Maximum episodes (default: 10)

    Returns:
        List of episode dicts with content, metadata, created_at.
    """
    brain = _get_brain_client(tenant_id)
    try:
        episodes = await brain.get_recent_episodes(
            tenant_id=tenant_id,
            user_id=user_id,
            limit=limit,
        )
        return [dict(ep) for ep in episodes]
    except Exception as e:
        logger.error("get_recent_episodes failed: %s", e)
        return [{"error": str(e)}]


# ============================================================================
# Agent Tools (Django DB)
# ============================================================================


@mcp.tool(tags={"agents", "query"})
async def list_agents() -> list[dict[str, Any]]:
    """List registered agents from Django DB.

    Returns:
        List of agents with agent_id, name, service, status.
    """
    try:
        from asgiref.sync import sync_to_async

        from contextunity.view.models import Agent

        @sync_to_async
        def _query():
            """query."""
            return list(
                Agent.objects.all().values(
                    "agent_id",
                    "agent_name",
                    "agent_type",
                    "service",
                    "status",
                )
            )

        return await _query()
    except Exception as e:
        logger.error("list_agents failed: %s", e)
        return [{"error": str(e)}]


@mcp.tool(tags={"agents", "query"})
async def get_agent_detail(agent_id: str) -> dict[str, Any]:
    """Get agent details from Django DB.

    Args:
        agent_id: Agent identifier

    Returns:
        Full agent configuration.
    """
    try:
        from asgiref.sync import sync_to_async

        from contextunity.view.models import Agent

        @sync_to_async
        def _query():
            """query."""
            row = Agent.objects.filter(agent_id=agent_id).values().first()
            return dict(row) if row else {"error": f"Agent {agent_id} not found"}

        return await _query()
    except Exception as e:
        logger.error("get_agent_detail failed: %s", e)
        return {"error": str(e)}


# ============================================================================
# Search Tools
# ============================================================================


@mcp.tool(tags={"search", "query"})
async def brain_search(
    query: str,
    tenant_id: str = "default",
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Semantic search across Brain knowledge.

    Args:
        query: Search query text
        tenant_id: Tenant identifier (default: "default")
        limit: Maximum results (default: 5)

    Returns:
        List of search results with content, score, metadata.
    """
    brain = _get_brain_client(tenant_id)
    try:
        results = await brain.search(
            tenant_id=tenant_id,
            query_text=query,
            limit=limit,
        )
        return [
            {
                "content": r.content,
                "score": r.score,
                "metadata": r.metadata,
            }
            for r in results
        ]
    except Exception as e:
        logger.error("brain_search failed: %s", e)
        return [{"error": str(e)}]


# ============================================================================
# Standalone run
# ============================================================================


def start_mcp_background():
    """Start MCP server in a background thread (streamable HTTP).

    Called from Django AppConfig.ready() to run alongside Django dev server.
    In production, MCP runs as a separate systemd unit.
    """
    import atexit
    import threading

    _loop = None

    def _run():
        """run."""
        nonlocal _loop
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
        logger.info("Starting MCP server on port %d", MCP_PORT)
        try:
            _loop.run_until_complete(mcp.run_http_async(host="127.0.0.1", port=MCP_PORT))
        except Exception as e:
            if "Shutdown" not in str(e):
                logger.error("MCP server failed: %s", e)
        finally:
            _loop.close()

    def _shutdown():
        """shutdown."""
        if _loop and _loop.is_running():
            _loop.call_soon_threadsafe(_loop.stop)
            logger.info("MCP server shutdown requested")

    atexit.register(_shutdown)

    thread = threading.Thread(target=_run, name="mcp-server", daemon=True)
    thread.start()
    logger.info("MCP server thread started (port %d)", MCP_PORT)


if __name__ == "__main__":
    import sys

    from django import setup as django_setup

    # Initialize Django when running standalone (separate systemd unit)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django_setup()

    if "--sse" in sys.argv:
        port = MCP_PORT
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        mcp.run(transport="sse", port=port)
    elif "--stdio" in sys.argv:
        mcp.run(transport="stdio")
    else:
        mcp.run(transport="streamable-http", port=MCP_PORT)

#!/usr/bin/env python
"""
ContextUnity Admin MCP Server — System Administration & Monitoring.

Exposes admin tools for ContextUnity ecosystem via Model Context Protocol (MCP).

Usage (stdio — for Cursor/Antigravity/Claude Desktop):
    uv run python -m contextunity.mcp.server

Usage (SSE — for web clients):
    uv run python -m contextunity.mcp.server --sse --port 8101
"""

from __future__ import annotations

import sys

from fastmcp import FastMCP

from contextunity.api.admin_client import AdminClient

# Create the MCP server
mcp = FastMCP(
    "ContextUnity Admin",
    instructions=(
        "ContextUnity Admin Dashboard — System Administration & Monitoring.\n\n"
        "## Available Tools\n\n"
        "### Service Health (tag: health)\n"
        "- `get_service_health` — Get health status of all ContextUnity services\n"
        "- `get_service_metrics` — Get detailed metrics for a specific service\n"
        "- `check_service_connectivity` — Test connectivity to a service\n\n"
        "### Memory Statistics (tag: memory)\n"
        "- `get_memory_stats` — Get statistics for all 5 memory layers\n"
        "- `get_memory_layer_stats` — Get statistics for a specific memory layer\n"
        "- `get_memory_usage` — Get memory usage breakdown\n"
        "- `browse_memory` — Browse memory contents for a user or agent\n\n"
        "### Agent Management (tag: agents)\n"
        "- `list_agents` — List all registered agents with their permissions\n"
        "- `get_agent_config` — Get configuration for a specific agent\n"
        "- `update_agent_permissions` — Update permissions for an agent\n"
        "- `get_agent_activity` — Get activity log for an agent\n\n"
        "### Trace Management (tag: traces)\n"
        "- `get_trace_details` — Get full trace details across all services\n"
        "- `search_traces` — Search traces by criteria\n"
        "- `get_trace_chain_of_thought` — Get chain of thought for a trace\n"
        "- `get_trace_langfuse` — Get Langfuse cross-reference URL for a trace\n\n"
        "### Analytics (tag: analytics)\n"
        "- `get_system_analytics` — Get system-wide analytics\n"
        "- `get_error_analytics` — Get error statistics and trends\n"
        "- `get_performance_analytics` — Get performance metrics\n\n"
        "### Self-Healing (tag: healing)\n"
        "- `detect_errors` — Detect errors across services\n"
        "- `heal_service` — Attempt to heal a service\n"
        "- `get_healing_status` — Get status of healing operations\n"
    ),
)

# Initialize admin client
admin_client = AdminClient(
    endpoint="unity.contextunity.ts.net:50056",
    mode="grpc",
)


# ============================================================================
# Service Health Tools
# ============================================================================


@mcp.tool(tags={"health", "query"})
async def get_service_health() -> dict:
    """Get health status of all ContextUnity services.

    Returns:
        Dictionary with service endpoints as keys and health status as values.
        Each status includes: status (healthy/degraded/unhealthy),
        latency_ms, version, uptime_seconds.
    """
    result = await admin_client.get_service_health()
    return result.payload


@mcp.tool(tags={"health", "query"})
async def get_service_metrics(service_endpoint: str) -> dict:
    """Get detailed metrics for a specific service.

    Args:
        service_endpoint: Service endpoint (e.g., "router.contextunity.ts.net:50051")

    Returns:
        Detailed metrics including CPU, memory, request rate, error rate, etc.
    """
    result = await admin_client.get_service_metrics(service_endpoint)
    return result.payload


@mcp.tool(tags={"health", "query"})
async def check_service_connectivity(service_endpoint: str) -> dict:
    """Test connectivity to a service.

    Args:
        service_endpoint: Service endpoint to test

    Returns:
        Connectivity test results including latency, success status, error message if any.
    """
    result = await admin_client.check_service_connectivity(service_endpoint)
    return result.payload


# ============================================================================
# Memory Statistics Tools
# ============================================================================


@mcp.tool(tags={"memory", "query"})
async def get_memory_stats(tenant_id: str | None = None) -> dict:
    """Get statistics for all 5 memory layers.

    Args:
        tenant_id: Optional tenant ID to filter by

    Returns:
        Statistics for all memory layers: semantic, episodic, entity, procedural, working.
    """
    result = await admin_client.get_memory_stats(tenant_id=tenant_id)
    return result.payload


@mcp.tool(tags={"memory", "query"})
async def get_memory_layer_stats(layer: str, tenant_id: str | None = None) -> dict:
    """Get statistics for a specific memory layer.

    Args:
        layer: Memory layer name (semantic, episodic, entity, procedural, working)
        tenant_id: Optional tenant ID to filter by

    Returns:
        Detailed statistics for the specified memory layer.
    """
    result = await admin_client.get_memory_layer_stats(layer=layer, tenant_id=tenant_id)
    return result.payload


@mcp.tool(tags={"memory", "query"})
async def get_memory_usage(tenant_id: str | None = None) -> dict:
    """Get memory usage breakdown.

    Args:
        tenant_id: Optional tenant ID to filter by

    Returns:
        Memory usage breakdown by layer, including sizes, counts, retention policies.
    """
    result = await admin_client.get_memory_usage(tenant_id=tenant_id)
    return result.payload


# ============================================================================
# Agent Management Tools
# ============================================================================


@mcp.tool(tags={"agents", "query"})
async def list_agents(service: str | None = None) -> dict:
    """List all registered agents with their permissions.

    Args:
        service: Optional service name to filter by (router, commerce, worker, brain, etc.)

    Returns:
        List of agents with their configurations, permissions, and status.
    """
    result = await admin_client.list_agents(service=service)
    return result.payload


@mcp.tool(tags={"agents", "query"})
async def get_agent_config(agent_id: str) -> dict:
    """Get configuration for a specific agent.

    Args:
        agent_id: Agent identifier

    Returns:
        Agent configuration including permissions, allowed/denied tools, role, etc.
    """
    result = await admin_client.get_agent_config(agent_id=agent_id)
    return result.payload


@mcp.tool(tags={"agents", "mutate"})
async def update_agent_permissions(agent_id: str, permissions: list[str]) -> dict:
    """Update permissions for an agent.

    Args:
        agent_id: Agent identifier
        permissions: List of permission strings (e.g., ["router:execute", "brain:read"])

    Returns:
        Updated agent configuration.
    """
    result = await admin_client.update_agent_permissions(
        agent_id=agent_id,
        permissions=permissions,
    )
    return result.payload


@mcp.tool(tags={"agents", "query"})
async def get_agent_activity(agent_id: str, hours: int = 24) -> dict:
    """Get activity log for an agent.

    Args:
        agent_id: Agent identifier
        hours: Number of hours to look back (default: 24)

    Returns:
        Activity log including requests, errors, performance metrics.
    """
    result = await admin_client.get_agent_activity(agent_id=agent_id, hours=hours)
    return result.payload


# ============================================================================
# Trace Management Tools
# ============================================================================


@mcp.tool(tags={"traces", "query"})
async def get_trace_details(trace_id: str) -> dict:
    """Get full trace details across all services.

    Args:
        trace_id: Trace identifier

    Returns:
        Complete trace details including units, chain_of_thought, memory_access, etc.
    """
    result = await admin_client.get_trace_details(trace_id=trace_id)
    return result.payload


@mcp.tool(tags={"traces", "query"})
async def search_traces(
    service: str | None = None,
    agent_id: str | None = None,
    status: str | None = None,
    hours: int = 24,
) -> dict:
    """Search traces by criteria.

    Args:
        service: Optional service name to filter by
        agent_id: Optional agent ID to filter by
        status: Optional status to filter by (success, error, pending)
        hours: Number of hours to look back (default: 24)

    Returns:
        List of matching traces with summary information.
    """
    result = await admin_client.search_traces(
        service=service,
        agent_id=agent_id,
        status=status,
        hours=hours,
    )
    return result.payload


@mcp.tool(tags={"traces", "query"})
async def get_trace_chain_of_thought(trace_id: str) -> dict:
    """Get chain of thought for a trace.

    Args:
        trace_id: Trace identifier

    Returns:
        Chain of thought steps with agent, action, status, timestamp.
    """
    result = await admin_client.get_trace_chain_of_thought(trace_id=trace_id)
    return result.payload


@mcp.tool(tags={"traces", "query"})
async def get_trace_langfuse(trace_id: str) -> dict:
    """Get Langfuse cross-reference URL for a trace.

    Args:
        trace_id: Internal trace identifier

    Returns:
        Langfuse URL, trace ID, and host information for opening in Langfuse UI.
    """
    result = await admin_client.get_trace_langfuse(trace_id=trace_id)
    return result.payload


@mcp.tool(tags={"memory", "query"})
async def browse_memory(
    user_id: str | None = None,
    tenant_id: str | None = None,
    memory_type: str = "episodic",
    hours: int = 24,
    limit: int = 50,
) -> dict:
    """Browse memory contents for a user or agent.

    Args:
        user_id: User or agent ID to browse memories for
        tenant_id: Optional tenant ID to filter by
        memory_type: Memory type: "episodic" or "entity" (default: "episodic")
        hours: Hours to look back (default: 24)
        limit: Maximum results to return (default: 50)

    Returns:
        List of memory entries with content, metadata, and timestamps.
    """
    result = await admin_client.browse_memory(
        user_id=user_id,
        tenant_id=tenant_id,
        memory_type=memory_type,
        hours=hours,
        limit=limit,
    )
    return result.payload


# ============================================================================
# Analytics Tools
# ============================================================================


@mcp.tool(tags={"analytics", "query"})
async def get_system_analytics(hours: int = 24) -> dict:
    """Get system-wide analytics.

    Args:
        hours: Number of hours to analyze (default: 24)

    Returns:
        System-wide analytics including request rates, success rates, latency, etc.
    """
    result = await admin_client.get_system_analytics(hours=hours)
    return result.payload


@mcp.tool(tags={"analytics", "query"})
async def get_error_analytics(hours: int = 24) -> dict:
    """Get error statistics and trends.

    Args:
        hours: Number of hours to analyze (default: 24)

    Returns:
        Error statistics including error types, frequencies, trends, affected services.
    """
    result = await admin_client.get_error_analytics(hours=hours)
    return result.payload


@mcp.tool(tags={"analytics", "query"})
async def get_performance_analytics(hours: int = 24) -> dict:
    """Get performance metrics.

    Args:
        hours: Number of hours to analyze (default: 24)

    Returns:
        Performance metrics including latency percentiles, throughput, resource usage.
    """
    result = await admin_client.get_performance_analytics(hours=hours)
    return result.payload


# ============================================================================
# Self-Healing Tools
# ============================================================================


@mcp.tool(tags={"healing", "query"})
async def detect_errors() -> dict:
    """Detect errors across services.

    Returns:
        List of detected errors with severity, service, description, and suggested fixes.
    """
    result = await admin_client.detect_errors()
    return result.payload


@mcp.tool(tags={"healing", "mutate"})
async def heal_service(service_endpoint: str, error_type: str | None = None) -> dict:
    """Attempt to heal a service.

    Args:
        service_endpoint: Service endpoint to heal
        error_type: Optional specific error type to target

    Returns:
        Healing operation result including actions taken, success status, new health status.
    """
    result = await admin_client.heal_service(
        service_endpoint=service_endpoint,
        error_type=error_type,
    )
    return result.payload


@mcp.tool(tags={"healing", "query"})
async def get_healing_status(service_endpoint: str | None = None) -> dict:
    """Get status of healing operations.

    Args:
        service_endpoint: Optional service endpoint to filter by

    Returns:
        Status of healing operations including recent attempts, success rate, pending operations.
    """
    result = await admin_client.get_healing_status(service_endpoint=service_endpoint)
    return result.payload


if __name__ == "__main__":
    if "--sse" in sys.argv:
        port = 8101
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        mcp.run(transport="sse", port=port)
    else:
        mcp.run(transport="stdio")

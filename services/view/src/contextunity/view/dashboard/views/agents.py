"""Agent views — agent list and detail.

Agent data comes from Django DB (auto-synced from Brain traces).
Execution statistics come from brain.agent_traces directly.
"""

import json
from typing import Any

from contextunity.core import get_contextunit_logger
from django.shortcuts import get_object_or_404, render

from contextunity.view.data import brain_db
from contextunity.view.models import Agent

logger = get_contextunit_logger(__name__)


def agents_list(request):
    """List all agents with statistics.

    Args:
        request (Any): The request payload containing parameters.
    """
    tenant_filter = request.GET.get("tenant", "")
    status_filter = request.GET.get("status", "")

    # Auto-sync agents from Brain traces (idempotent, updates existing records)
    synced = brain_db.sync_agents_from_traces()
    if synced:
        logger.info("Synced %d agents from Brain traces", synced)

    agents_qs = Agent.objects.all()
    if tenant_filter:
        agents_qs = agents_qs.filter(tenant_id=tenant_filter)
    if status_filter:
        agents_qs = agents_qs.filter(status=status_filter)

    # Get trace stats per agent
    trace_stats = brain_db.get_trace_stats()
    trace_by_agent = trace_stats.get("by_agent", {})

    def _match_agent_traces(registered_id: str) -> dict[str, Any]:
        """Match registered agent_id against trace agent_ids.

        Args:
            registered_id (str): The registered id parameter.

        Returns:
            dict: The dictionary payload containing results.
        """
        if registered_id in trace_by_agent:
            return trace_by_agent[registered_id]
        # Extract key segments (split on ':'). Skip generic words.
        generic = {"router", "dispatcher", "handler", "agent", "service", "contextunity.router"}
        reg_parts = {p for p in registered_id.split(":") if p not in generic}
        for trace_agent_id, trace_data in trace_by_agent.items():
            trace_parts = {p for p in trace_agent_id.split(":") if p not in generic}
            if reg_parts & trace_parts:  # Any segment in common
                return trace_data
        return {}

    agents = []
    for agent in agents_qs:
        agent_traces = _match_agent_traces(agent.agent_id)
        total = agent_traces.get("count", agent.request_count)
        avg_ms = agent_traces.get("avg_timing_ms", 0)

        success_rate = 100 if total > 0 else 0

        agents.append(
            {
                "agent": agent,
                "stats": {
                    "total": total,
                    "completed": total,
                    "failed": agent.error_count,
                    "avg_duration_ms": avg_ms if avg_ms else None,
                },
                "success_rate": success_rate,
            }
        )

    context = {
        "agents": agents,
        "tenant_filter": tenant_filter,
        "status_filter": status_filter,
        "tenants": Agent.objects.values_list("tenant_id", flat=True).distinct(),
    }
    return render(request, "dashboard/agents.html", context)


def agent_detail(request, pk):
    """Agent detail view. Execution history from Brain traces.

    Args:
        request (Any): The request payload containing parameters.
        pk (Any): The pk parameter.
    """
    agent = get_object_or_404(Agent, pk=pk)

    # Get traces for this specific agent (exact or segment overlap match)
    generic = {"router", "dispatcher", "handler", "agent", "service", "contextunity.router"}
    reg_parts = {p for p in agent.agent_id.split(":") if p not in generic}
    all_traces = brain_db.get_traces(limit=200)
    agent_traces = [
        t
        for t in all_traces
        if t.get("agent_id") == agent.agent_id
        or reg_parts & {p for p in (t.get("agent_id") or "").split(":") if p not in generic}
    ]

    # Compute stats
    total = len(agent_traces)
    total_tokens = 0
    total_cost = 0.0
    timing_values = []
    for t in agent_traces:
        usage = t.get("token_usage") or {}
        total_tokens += int(usage.get("total_tokens", 0) or 0)
        total_cost += brain_db.estimate_trace_cost(t)
        ms = t.get("timing_ms")
        if ms:
            timing_values.append(ms)

    avg_duration_ms = int(sum(timing_values) / len(timing_values)) if timing_values else 0

    # Map traces to execution format that the template expects
    executions = []
    for t in agent_traces[:20]:
        trace_id = str(t.get("id", ""))
        usage = t.get("token_usage") or {}
        tokens = int(usage.get("total_tokens", 0) or 0)
        tool_calls = t.get("tool_calls") or []

        # Determine status from tool calls
        has_error = any(tc.get("status") == "error" for tc in tool_calls)
        status = "failed" if has_error else "completed"

        executions.append(
            {
                "trace_id": trace_id,
                "short_id": trace_id[:12] + "…" if len(trace_id) > 12 else trace_id,
                "status": status,
                "duration_ms": t.get("timing_ms"),
                "tokens_used": tokens,
                "tool_count": len(tool_calls),
                "graph_name": t.get("graph_name", ""),
                "model_key": (t.get("metadata") or {}).get("model_key", ""),
                "cost_usd": brain_db.estimate_trace_cost(t),
                "created_at": t.get("created_at"),
            }
        )

    context = {
        "agent": agent,
        "executions": executions,
        "stats": {
            "total": total,
            "completed": total - agent.error_count,
            "failed": agent.error_count,
            "avg_duration_ms": avg_duration_ms,
            "total_tokens": total_tokens,
            "total_cost": round(total_cost, 6),
        },
        "recent_events": [],
        "error_events": [],
        "success_rate": round(((total - agent.error_count) / total * 100) if total > 0 else 0, 1),
    }
    return render(request, "dashboard/agent_detail.html", context)


def agent_hierarchy(request, trace_id: str | None = None):
    """Visualize agent hierarchy from trace data.

    Args:
        request (Any): The request payload containing parameters.
        trace_id (str): The trace id parameter.
    """
    if not trace_id:
        trace_id = request.GET.get("trace_id")

    events = []
    if trace_id:
        all_traces = brain_db.get_traces(limit=500)
        events = [
            t for t in all_traces if t.get("session_id") == trace_id or t.get("id") == trace_id
        ]

    hierarchy = _build_agent_hierarchy(events)

    context = {
        "trace_id": trace_id or "",
        "hierarchy": hierarchy,
        "hierarchy_json": json.dumps(hierarchy),
        "total_events": len(events),
    }
    return render(request, "dashboard/agent_hierarchy.html", context)


def _build_agent_hierarchy(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Build agent hierarchy tree from trace events.

    Args:
        events (list[dict]): The events parameter.

    Returns:
        dict: The dictionary payload containing results.
    """
    nodes = {}
    edges = []

    for event in events:
        metadata = event.get("metadata") or {}
        provenance = metadata.get("provenance", [])

        if not provenance:
            agent_id = event.get("agent_id", "")
            if agent_id and agent_id not in nodes:
                nodes[agent_id] = {
                    "id": agent_id,
                    "label": agent_id.replace(":", " ").title(),
                    "type": (
                        agent_id.split(":")[0]
                        if ":" in agent_id
                        else (event.get("tenant_id") or agent_id or "agent")
                    ),
                    "children": [],
                }
            continue

        agent_ids = []
        for prov in provenance:
            parts = prov.split(":")
            if len(parts) >= 2:
                service = parts[0]
                agent_part = parts[1]
                if len(parts) >= 3 and parts[1] == "subagent":
                    aid = f"{service}:{parts[1]}:{parts[2]}"
                else:
                    aid = f"{service}:{agent_part}"
                agent_ids.append(aid)

        for i in range(len(agent_ids) - 1):
            parent_id = agent_ids[i]
            child_id = agent_ids[i + 1]

            if parent_id not in nodes:
                nodes[parent_id] = {
                    "id": parent_id,
                    "label": parent_id.replace(":", " ").title(),
                    "type": parent_id.split(":")[0],
                    "children": [],
                }
            if child_id not in nodes:
                nodes[child_id] = {
                    "id": child_id,
                    "label": child_id.replace(":", " ").title(),
                    "type": child_id.split(":")[0],
                    "children": [],
                }

            edge_key = (parent_id, child_id)
            if edge_key not in edges:
                edges.append(edge_key)
                nodes[parent_id]["children"].append(child_id)

    all_children = set()
    for node in nodes.values():
        all_children.update(node["children"])

    root_nodes = [nid for nid in nodes if nid not in all_children]

    def build_tree(node_id: str) -> dict[str, Any]:
        """Recursively build a tree of nodes from the adjacency map.

        Args:
            node_id (str): The node id parameter.

        Returns:
            dict: The dictionary payload containing results.
        """
        node = nodes[node_id]
        return {
            "id": node["id"],
            "label": node["label"],
            "type": node["type"],
            "children": [build_tree(child_id) for child_id in node["children"]],
        }

    tree = [build_tree(root_id) for root_id in root_nodes]
    return {
        "tree": tree,
        "nodes": list(nodes.values()),
        "edges": [{"from": parent, "to": child} for parent, child in edges],
    }

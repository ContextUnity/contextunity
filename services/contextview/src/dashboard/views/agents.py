"""Agent views — agent list and detail.

Agent data comes from Django DB (auto-synced from Brain traces).
Execution statistics come from brain.agent_traces directly.
"""

import json
import logging

from django.shortcuts import get_object_or_404, render

from src.contextunity.data import brain_db
from src.contextunity.models import Agent

logger = logging.getLogger(__name__)


def agents_list(request):
    """List all agents with statistics."""
    service_filter = request.GET.get("service", "")
    status_filter = request.GET.get("status", "")

    # Auto-sync agents from Brain traces if none exist
    if Agent.objects.count() == 0:
        synced = brain_db.sync_agents_from_traces()
        if synced:
            logger.info("Auto-synced %d agents from Brain traces", synced)

    agents_qs = Agent.objects.all()
    if service_filter:
        agents_qs = agents_qs.filter(service=service_filter)
    if status_filter:
        agents_qs = agents_qs.filter(status=status_filter)

    # Get trace stats per agent
    trace_stats = brain_db.get_trace_stats()
    trace_by_agent = trace_stats.get("by_agent", {})

    agents = []
    for agent in agents_qs:
        agent_traces = trace_by_agent.get(agent.agent_id, {})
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
        "service_filter": service_filter,
        "status_filter": status_filter,
        "services": Agent.objects.values_list("service", flat=True).distinct(),
    }
    return render(request, "dashboard/agents.html", context)


def agent_detail(request, pk):
    """Agent detail view. Execution history from Brain traces."""
    agent = get_object_or_404(Agent, pk=pk)

    # Get traces for this specific agent
    all_traces = brain_db.get_traces(limit=200)
    agent_traces = [t for t in all_traces if t.get("agent_id") == agent.agent_id]

    # Compute stats
    total = len(agent_traces)
    total_tokens = 0
    for t in agent_traces:
        usage = t.get("token_usage") or {}
        total_tokens += usage.get("total_tokens", 0)

    context = {
        "agent": agent,
        "executions": agent_traces[:20],  # Recent 20
        "stats": {
            "total": total,
            "completed": total,
            "failed": agent.error_count,
            "avg_duration_ms": None,
            "total_tokens": total_tokens,
            "total_cost": 0,
        },
        "recent_events": [],
        "error_events": [],
        "success_rate": 100 if total > 0 else 0,
    }
    return render(request, "dashboard/agent_detail.html", context)


def agent_hierarchy(request, trace_id: str = None):
    """Visualize agent hierarchy from trace data."""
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


def _build_agent_hierarchy(events: list[dict]) -> dict:
    """Build agent hierarchy tree from trace events."""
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
                    "type": agent_id.split(":")[0] if ":" in agent_id else "unknown",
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

    def build_tree(node_id: str) -> dict:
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

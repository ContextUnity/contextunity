"""Agent views — agent list and detail.

Agent data comes from Django DB (auto-synced from Brain traces).
Execution statistics come from brain.agent_traces directly.
"""

from __future__ import annotations

import json

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import (
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_json_dict_map,
    as_str,
    object_attr,
)
from contextunity.core.types import JsonDict
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render

from contextunity.view.data import brain_db
from contextunity.view.models import Agent
from contextunity.view.typing import TemplateContext

logger = get_contextunit_logger(__name__)

_GENERIC_AGENT_PARTS = frozenset(
    {"router", "dispatcher", "handler", "agent", "service", "contextunity.router"}
)


def _trace_agent_parts(agent_id: object) -> set[str]:
    return {p for p in as_str(agent_id).split(":") if p not in _GENERIC_AGENT_PARTS}


def _match_agent_traces(
    registered_id: str,
    trace_by_agent: dict[str, JsonDict],
) -> JsonDict:
    if registered_id in trace_by_agent:
        return trace_by_agent[registered_id]
    reg_parts = _trace_agent_parts(registered_id)
    for trace_agent_id, trace_data in trace_by_agent.items():
        if reg_parts & _trace_agent_parts(trace_agent_id):
            return trace_data
    return {}


def agents_list(request: HttpRequest) -> HttpResponse:
    """List all agents with statistics."""
    tenant_filter = as_str(request.GET.get("tenant"))
    status_filter = as_str(request.GET.get("status"))

    synced = brain_db.sync_agents_from_traces()
    if synced:
        logger.info("Synced %d agents from Brain traces", synced)

    agents_qs = Agent.objects.all()
    if tenant_filter:
        agents_qs = agents_qs.filter(tenant_id=tenant_filter)
    if status_filter:
        agents_qs = agents_qs.filter(status=status_filter)

    trace_stats = brain_db.get_trace_stats()
    trace_by_agent = as_json_dict_map(trace_stats.get("by_agent"))

    agents: list[dict[str, object]] = []
    for agent in agents_qs:
        agent_id = as_str(object_attr(agent, "agent_id"))
        agent_traces = _match_agent_traces(agent_id, trace_by_agent)
        default_total = as_int(object_attr(agent, "request_count"))
        total = as_int(agent_traces.get("count"), default=default_total)
        avg_ms = as_int(agent_traces.get("avg_timing_ms"))

        success_rate = 100 if total > 0 else 0

        agents.append(
            {
                "agent": agent,
                "stats": {
                    "total": total,
                    "completed": total,
                    "failed": as_int(object_attr(agent, "error_count")),
                    "avg_duration_ms": avg_ms if avg_ms else None,
                },
                "success_rate": success_rate,
            }
        )

    context: TemplateContext = {
        "agents": agents,
        "tenant_filter": tenant_filter,
        "status_filter": status_filter,
        "tenants": Agent.objects.values_list("tenant_id", flat=True).distinct(),
    }
    return render(request, "dashboard/agents.html", context)


def agent_detail(request: HttpRequest, pk: int) -> HttpResponse:
    """Agent detail view. Execution history from Brain traces."""
    agent = get_object_or_404(Agent, pk=pk)

    agent_id = as_str(object_attr(agent, "agent_id"))
    reg_parts = _trace_agent_parts(agent_id)
    all_traces = brain_db.get_traces(limit=200)
    agent_traces = [
        trace
        for trace in all_traces
        if as_str(trace.get("agent_id")) == agent_id
        or reg_parts & _trace_agent_parts(trace.get("agent_id"))
    ]

    total = len(agent_traces)
    total_tokens = 0
    total_cost = 0.0
    timing_values: list[int] = []
    for trace in agent_traces:
        usage = as_json_dict(trace.get("token_usage"))
        total_tokens += as_int(usage.get("total_tokens"))
        total_cost += brain_db.estimate_trace_cost(trace)
        timing_ms = trace.get("timing_ms")
        if isinstance(timing_ms, (int, float)) and not isinstance(timing_ms, bool):
            timing_values.append(int(timing_ms))

    avg_duration_ms = int(sum(timing_values) / len(timing_values)) if timing_values else 0

    executions: list[JsonDict] = []
    for trace in agent_traces[:20]:
        trace_id = as_str(trace.get("id"))
        usage = as_json_dict(trace.get("token_usage"))
        tokens = as_int(usage.get("total_tokens"))
        tool_calls = as_json_dict_list(trace.get("tool_calls"))

        has_error = any(as_str(tc.get("status")) == "error" for tc in tool_calls)
        status = "failed" if has_error else "completed"

        executions.append(
            {
                "trace_id": trace_id,
                "short_id": trace_id[:12] + "…" if len(trace_id) > 12 else trace_id,
                "status": status,
                "duration_ms": trace.get("timing_ms"),
                "tokens_used": tokens,
                "tool_count": len(tool_calls),
                "graph_name": as_str(trace.get("graph_name")),
                "model_key": as_str(as_json_dict(trace.get("metadata")).get("model_key")),
                "cost_usd": brain_db.estimate_trace_cost(trace),
                "created_at": trace.get("created_at"),
            }
        )

    context: TemplateContext = {
        "agent": agent,
        "executions": executions,
        "stats": {
            "total": total,
            "completed": total - as_int(object_attr(agent, "error_count")),
            "failed": as_int(object_attr(agent, "error_count")),
            "avg_duration_ms": avg_duration_ms,
            "total_tokens": total_tokens,
            "total_cost": round(total_cost, 6),
        },
        "recent_events": [],
        "error_events": [],
        "success_rate": round(
            ((total - as_int(object_attr(agent, "error_count"))) / total * 100) if total > 0 else 0,
            1,
        ),
    }
    return render(request, "dashboard/agent_detail.html", context)


def agent_hierarchy(request: HttpRequest, trace_id: str | None = None) -> HttpResponse:
    """Visualize agent hierarchy from trace data."""
    resolved_trace_id = trace_id or as_str(request.GET.get("trace_id"))

    events: list[JsonDict] = []
    if resolved_trace_id:
        all_traces = brain_db.get_traces(limit=500)
        events = [
            trace
            for trace in all_traces
            if as_str(trace.get("session_id")) == resolved_trace_id
            or as_str(trace.get("id")) == resolved_trace_id
        ]

    hierarchy = _build_agent_hierarchy(events)

    context: TemplateContext = {
        "trace_id": resolved_trace_id,
        "hierarchy": hierarchy,
        "hierarchy_json": json.dumps(hierarchy),
        "total_events": len(events),
    }
    return render(request, "dashboard/agent_hierarchy.html", context)


def _build_agent_hierarchy(events: list[JsonDict]) -> dict[str, object]:
    """Build agent hierarchy tree from trace events."""
    nodes: dict[str, JsonDict] = {}
    edges: list[tuple[str, str]] = []

    for event in events:
        metadata = as_json_dict(event.get("metadata"))
        provenance = metadata.get("provenance")

        if not isinstance(provenance, list):
            agent_id = as_str(event.get("agent_id"))
            if agent_id and agent_id not in nodes:
                nodes[agent_id] = {
                    "id": agent_id,
                    "label": agent_id.replace(":", " ").title(),
                    "type": (
                        agent_id.split(":")[0]
                        if ":" in agent_id
                        else as_str(event.get("tenant_id"), default="agent")
                    ),
                    "children": [],
                }
            continue

        agent_ids: list[str] = []
        for prov in provenance:
            prov_str = prov if isinstance(prov, str) else as_str(prov)
            parts = prov_str.split(":")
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
                parent_children = nodes[parent_id].get("children")
                if isinstance(parent_children, list):
                    parent_children.append(child_id)

    all_children: set[str] = set()
    for node in nodes.values():
        children = node.get("children")
        if isinstance(children, list):
            for child in children:
                if isinstance(child, str):
                    all_children.add(child)

    root_nodes = [nid for nid in nodes if nid not in all_children]

    def build_tree(node_id: str) -> JsonDict:
        node = nodes[node_id]
        children_raw = node.get("children")
        child_ids: list[str] = []
        if isinstance(children_raw, list):
            for child in children_raw:
                if isinstance(child, str):
                    child_ids.append(child)
        return {
            "id": node["id"],
            "label": node["label"],
            "type": node["type"],
            "children": [build_tree(child_id) for child_id in child_ids],
        }

    tree = [build_tree(root_id) for root_id in root_nodes]
    return {
        "tree": tree,
        "nodes": list(nodes.values()),
        "edges": [{"from": parent, "to": child} for parent, child in edges],
    }

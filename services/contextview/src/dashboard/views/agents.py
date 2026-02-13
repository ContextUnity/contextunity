"""Agent views — agent list and detail."""

import asyncio
from typing import Any, Dict, List

from django.db.models import Count, Q, Avg
from django.shortcuts import get_object_or_404, render

from src.contextunity.models import Agent, AgentExecution, AgentEvent
from src.contextunity.data.brain_client import BrainDataClient


def agents_list(request):
    """List all agents with statistics."""
    service_filter = request.GET.get("service", "")
    status_filter = request.GET.get("status", "")
    
    agents_qs = Agent.objects.all()
    
    if service_filter:
        agents_qs = agents_qs.filter(service=service_filter)
    if status_filter:
        agents_qs = agents_qs.filter(status=status_filter)
    
    # Add statistics
    agents = []
    for agent in agents_qs:
        executions = AgentExecution.objects.filter(agent=agent)
        stats = executions.aggregate(
            total=Count("id"),
            completed=Count("id", filter=Q(status="completed")),
            failed=Count("id", filter=Q(status="failed")),
            avg_duration_ms=Avg("duration_ms"),
        )
        
        agents.append({
            "agent": agent,
            "stats": stats,
            "success_rate": round(
                (stats["completed"] or 0) / (stats["total"] or 1) * 100, 1
            ) if stats["total"] else 0,
        })
    
    context = {
        "agents": agents,
        "service_filter": service_filter,
        "status_filter": status_filter,
        "services": Agent.objects.values_list("service", flat=True).distinct(),
    }
    return render(request, "dashboard/agents.html", context)


def agent_detail(request, pk):
    """Agent detail view with execution history."""
    agent = get_object_or_404(Agent, pk=pk)
    
    # Recent executions
    executions = AgentExecution.objects.filter(agent=agent).order_by("-started_at")[:50]
    
    # Statistics
    stats = AgentExecution.objects.filter(agent=agent).aggregate(
        total=Count("id"),
        completed=Count("id", filter=Q(status="completed")),
        failed=Count("id", filter=Q(status="failed")),
        avg_duration_ms=Avg("duration_ms"),
        total_tokens=Count("tokens_used"),
        total_cost=Count("cost_usd"),
    )
    
    # Recent events
    recent_events = AgentEvent.objects.filter(
        execution__agent=agent
    ).order_by("-created_at")[:20]
    
    # Error events
    error_events = AgentEvent.objects.filter(
        execution__agent=agent,
        event_type="error",
    ).order_by("-created_at")[:10]
    
    context = {
        "agent": agent,
        "executions": executions,
        "stats": stats,
        "recent_events": recent_events,
        "error_events": error_events,
        "success_rate": round(
            (stats["completed"] or 0) / (stats["total"] or 1) * 100, 1
        ) if stats["total"] else 0,
    }
    return render(request, "dashboard/agent_detail.html", context)


def agent_hierarchy(request, trace_id: str = None):
    """Visualize agent hierarchy from provenance chain.
    
    Args:
        trace_id: Optional trace ID to filter by specific trace
    """
    import os
    
    # Get trace_id from query params if not in URL
    if not trace_id:
        trace_id = request.GET.get("trace_id")
    
    # Initialize Brain client
    brain_endpoint = os.getenv("CONTEXT_BRAIN_URL", "brain.contextunity.ts.net:50051")
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    brain_client = BrainDataClient(
        brain_endpoint=brain_endpoint,
        redis_url=redis_url,
    )
    
    # Get episodic events with provenance
    events = asyncio.run(
        brain_client.get_episodic_events(
            trace_id=trace_id,
            hours=168,  # 7 days
            limit=1000,
        )
    )
    
    # Build hierarchy tree from provenance
    hierarchy = _build_agent_hierarchy(events)
    
    import json
    
    context = {
        "trace_id": trace_id or "",
        "hierarchy": hierarchy,
        "hierarchy_json": json.dumps(hierarchy),  # For JavaScript
        "total_events": len(events),
    }
    
    return render(request, "dashboard/agent_hierarchy.html", context)


def _build_agent_hierarchy(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build agent hierarchy tree from episodic events.
    
    Args:
        events: List of episodic events with provenance
    
    Returns:
        Hierarchy tree structure for visualization
    """
    # Parse provenance to extract agent relationships
    nodes = {}  # {agent_id: node_data}
    edges = []  # [(parent_id, child_id, step_name)]
    
    for event in events:
        metadata = event.get("metadata", {})
        provenance = metadata.get("provenance", [])
        
        if not provenance:
            continue
        
        # Extract agent IDs from provenance
        # Format: "router:dispatcher", "worker:subagent:123", "subagent:123:step:start"
        agent_ids = []
        for prov in provenance:
            parts = prov.split(":")
            if len(parts) >= 2:
                service = parts[0]
                agent_part = parts[1]
                
                # Handle sub-agent IDs
                if len(parts) >= 3 and parts[1] == "subagent":
                    agent_id = f"{service}:{parts[1]}:{parts[2]}"
                else:
                    agent_id = f"{service}:{agent_part}"
                
                agent_ids.append(agent_id)
        
        # Build parent-child relationships
        for i in range(len(agent_ids) - 1):
            parent_id = agent_ids[i]
            child_id = agent_ids[i + 1]
            
            # Create nodes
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
            
            # Add edge if not exists
            edge_key = (parent_id, child_id)
            if edge_key not in edges:
                edges.append(edge_key)
                nodes[parent_id]["children"].append(child_id)
    
    # Find root nodes (nodes without parents)
    all_children = set()
    for node in nodes.values():
        all_children.update(node["children"])
    
    root_nodes = [node_id for node_id in nodes.keys() if node_id not in all_children]
    
    # Build tree structure
    def build_tree(node_id: str) -> Dict[str, Any]:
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

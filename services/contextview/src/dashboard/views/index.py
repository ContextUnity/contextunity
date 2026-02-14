"""Dashboard index — KPI overview with service breakdown.

Reads data directly from Brain's PostgreSQL schema.
"""

import logging

from django.shortcuts import render

from src.contextunity.data import brain_db
from src.contextunity.models import Agent

logger = logging.getLogger(__name__)


def index(request):
    """Dashboard overview page with KPIs and service breakdown."""
    time_range = request.GET.get("range", "24h")

    # Agent counts (from Django DB — synced from Brain traces)
    total_agents = Agent.objects.count()
    active_agents = Agent.objects.filter(status="active").count()

    # Brain data stats (direct from brain schema)
    trace_stats = brain_db.get_trace_stats()
    episode_stats = brain_db.get_episode_stats()
    knowledge_stats = brain_db.get_knowledge_stats()

    # Auto-sync agents from traces on dashboard load
    if total_agents == 0:
        synced = brain_db.sync_agents_from_traces()
        if synced > 0:
            total_agents = Agent.objects.count()
            active_agents = Agent.objects.filter(status="active").count()
            logger.info("Auto-synced %d agents from Brain traces", synced)

    # Service breakdown
    services = {}
    agents_by_service = Agent.objects.values("service").distinct()
    for svc in agents_by_service:
        svc_name = svc["service"]
        svc_agents = Agent.objects.filter(service=svc_name)
        services[svc_name] = {
            "total_agents": svc_agents.count(),
            "active_agents": svc_agents.filter(status="active").count(),
            "total_requests": sum(a.request_count for a in svc_agents),
            "total_errors": sum(a.error_count for a in svc_agents),
        }

    # Build per-agent trace breakdown
    agent_trace_breakdown = trace_stats.get("by_agent", {})

    context = {
        "time_range": time_range,
        # KPIs
        "total_agents": total_agents,
        "active_agents": active_agents,
        "total_traces": trace_stats.get("total", 0),
        "total_episodes": episode_stats.get("total", 0),
        "total_knowledge_nodes": knowledge_stats.get("total", 0),
        # Breakdowns
        "services": services,
        "trace_by_agent": agent_trace_breakdown,
        "trace_by_graph": trace_stats.get("by_graph", {}),
        "knowledge_by_kind": knowledge_stats.get("by_kind", {}),
        "knowledge_by_source": knowledge_stats.get("by_source", {}),
        # Timestamps
        "episode_oldest": episode_stats.get("oldest"),
        "episode_newest": episode_stats.get("newest"),
    }
    return render(request, "dashboard/index.html", context)

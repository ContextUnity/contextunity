"""Dashboard index — KPI overview with analytics.

Reads data directly from Brain's PostgreSQL schema.
"""

import json

from contextunity.core import get_contextunit_logger
from django.shortcuts import render

from contextunity.view.data import brain_db
from contextunity.view.models import Agent

logger = get_contextunit_logger(__name__)


def index(request):
    """Dashboard overview page with rich analytics."""
    time_range = request.GET.get("range", "24h")

    # Agent counts (from Django DB — synced from Brain traces)
    total_agents = Agent.objects.count()
    active_agents = Agent.objects.filter(status="active").count()

    # Brain data stats (direct from brain schema)
    trace_stats = brain_db.get_trace_stats()
    episode_stats = brain_db.get_episode_stats()
    knowledge_stats = brain_db.get_knowledge_stats()

    # Rich analytics summary
    analytics = brain_db.get_analytics_summary()

    # Auto-sync agents from traces on dashboard load
    if total_agents == 0:
        synced = brain_db.sync_agents_from_traces()
        if synced > 0:
            total_agents = Agent.objects.count()
            active_agents = Agent.objects.filter(status="active").count()
            logger.info("Auto-synced %d agents from Brain traces", synced)

    from contextunity.core.discovery import discover_services, get_registered_projects

    services_state = {}
    expected_services = ["brain", "router", "worker", "shield", "zero"]
    for svc in expected_services:
        try:
            services_state[svc] = discover_services(svc)
        except Exception:
            services_state[svc] = []

    try:
        registered_projects = get_registered_projects()
    except Exception:
        registered_projects = []

    # Per-agent trace breakdown
    agent_trace_breakdown = trace_stats.get("by_agent", {})

    # Sparkline data for JS chart
    traces_per_hour_json = json.dumps(analytics.get("traces_per_hour", []))

    context = {
        "time_range": time_range,
        # KPIs
        "total_agents": total_agents,
        "active_agents": active_agents,
        "total_traces": trace_stats.get("total", 0),
        "total_episodes": episode_stats.get("total", 0),
        "total_knowledge_nodes": knowledge_stats.get("total", 0),
        # Analytics
        "traces_24h": analytics.get("traces_24h", 0),
        "traces_1h": analytics.get("traces_1h", 0),
        "avg_timing_ms": analytics.get("avg_timing_ms", 0),
        "p95_timing_ms": analytics.get("p95_timing_ms", 0),
        "total_tokens": analytics.get("total_tokens", 0),
        "tokens_24h_total": analytics.get("tokens_24h_total", 0),
        "total_cost": f"{analytics.get('total_cost', 0):.4f}",
        "cost_24h_total": f"{analytics.get('cost_24h_total', 0):.4f}",
        "unique_sessions": analytics.get("unique_sessions", 0),
        "unique_users": analytics.get("unique_users", 0),
        "tool_usage": analytics.get("tool_usage", {}),
        "traces_per_hour_json": traces_per_hour_json,
        "security_event_count": analytics.get("security_event_count", 0),
        # Breakdowns
        "services_state": services_state,
        "registered_projects": registered_projects,
        "trace_by_agent": agent_trace_breakdown,
        "trace_by_graph": trace_stats.get("by_graph", {}),
        "knowledge_by_kind": knowledge_stats.get("by_kind", {}),
        "knowledge_by_source": knowledge_stats.get("by_source", {}),
        # Timestamps
        "episode_oldest": episode_stats.get("oldest"),
        "episode_newest": episode_stats.get("newest"),
    }
    return render(request, "dashboard/index.html", context)

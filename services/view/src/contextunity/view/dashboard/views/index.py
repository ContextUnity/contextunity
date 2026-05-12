"""Dashboard index — KPI overview with analytics.

Reads data directly from Brain's PostgreSQL schema.
"""

import json
import socket

from contextunity.core import get_contextunit_logger
from django.shortcuts import render

from contextunity.view.data import brain_db
from contextunity.view.models import Agent

logger = get_contextunit_logger(__name__)


def _tcp_probe(host: str, port: int, timeout: float = 0.2) -> bool:
    """Quick check if a TCP port is listening. Non-blocking, 200ms timeout."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ConnectionRefusedError):
        return False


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

    from contextunity.core.config import get_core_config
    from contextunity.core.discovery import ServiceInfo, discover_services, get_registered_projects

    _is_local = get_core_config().local_mode

    # Default gRPC ports per service (used for TCP probe fallback)
    _default_ports = {
        "brain": ("localhost", 50051),
        "router": ("localhost", 50050),
        "worker": ("localhost", 50052),
        "shield": ("localhost", 50054),
        "zero": ("localhost", 50055),
    }

    # Determine which services are expected based on config
    config = get_core_config()
    expected_services = ["brain", "router", "worker"]
    if config.shield_url:
        expected_services.append("shield")
    if config.zero_url:
        expected_services.append("zero")

    _instance_label = "local" if _is_local else "standalone"

    services_state: dict[str, list] = {}

    for svc in expected_services:
        # 1. Always try Redis discovery first
        try:
            found = discover_services(svc)
        except Exception:
            found = []

        if found:
            services_state[svc] = found
            continue

        # 2. Fallback: TCP probe on default port
        host, port = _default_ports.get(svc, ("localhost", 0))
        if port and _tcp_probe(host, port):
            services_state[svc] = [
                ServiceInfo(
                    service=svc,
                    instance=_instance_label,
                    endpoint=f"{host}:{port}",
                    tenants=[],
                )
            ]
        else:
            services_state[svc] = []

    # Services disabled by config shown as offline
    for svc in ("shield", "zero"):
        if svc not in services_state:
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
        "total_episodes": episode_stats.get("total_episodes", 0),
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
        "is_local_mode": _is_local,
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

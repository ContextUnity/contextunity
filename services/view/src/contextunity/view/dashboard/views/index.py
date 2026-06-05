"""Dashboard index — KPI overview with analytics.

Reads data directly from Brain's PostgreSQL schema.
"""

from __future__ import annotations

import json
import socket

from contextunity.core import get_contextunit_logger
from contextunity.core.discovery import ServiceInfo, discover_services, get_registered_projects
from contextunity.core.narrowing import (
    as_float,
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_json_dict_map,
    as_str,
    json_dict_list_as_json,
)
from contextunity.core.types import JsonDict
from django.http import HttpResponse
from django.shortcuts import render

from contextunity.view.data import brain_db
from contextunity.view.data.brain_db.schemas import EpisodeStats
from contextunity.view.models import Agent
from contextunity.view.typing import AuthenticatedHttpRequest, TemplateContext

logger = get_contextunit_logger(__name__)

_DEFAULT_PORTS: dict[str, tuple[str, int]] = {
    "brain": ("localhost", 50051),
    "router": ("localhost", 50050),
    "worker": ("localhost", 50052),
    "shield": ("localhost", 50054),
}


def _tcp_probe(host: str, port: int, timeout: float = 0.2) -> bool:
    """Quick check if a TCP port is listening. Non-blocking, 200ms timeout."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ConnectionRefusedError):
        return False


def _int_map(raw: object) -> dict[str, int]:
    return {key: as_int(value) for key, value in as_json_dict(raw).items()}


def index(request: AuthenticatedHttpRequest) -> HttpResponse:
    """Dashboard overview page with rich analytics."""
    time_range = as_str(request.GET.get("range"), default="24h")

    total_agents = Agent.objects.count()
    active_agents = Agent.objects.filter(status="active").count()

    trace_stats = brain_db.get_trace_stats()
    episode_stats: EpisodeStats = brain_db.get_episode_stats()
    knowledge_stats = brain_db.get_knowledge_stats()
    analytics = brain_db.get_analytics_summary()

    if total_agents == 0:
        synced = brain_db.sync_agents_from_traces()
        if synced > 0:
            total_agents = Agent.objects.count()
            active_agents = Agent.objects.filter(status="active").count()
            logger.info("Auto-synced %d agents from Brain traces", synced)

    from contextunity.core.config import get_core_config

    config = get_core_config()
    is_local = config.local_mode
    instance_label = "local" if is_local else "standalone"

    expected_services = ["brain", "router", "worker"]
    if config.shield_url:
        expected_services.append("shield")

    services_state: dict[str, list[ServiceInfo]] = {}

    for svc in expected_services:
        try:
            found = discover_services(svc)
        except Exception:
            found = []

        if found:
            services_state[svc] = found
            continue

        host, port = _DEFAULT_PORTS.get(svc, ("localhost", 0))
        if port and _tcp_probe(host, port):
            services_state[svc] = [
                ServiceInfo(
                    service=svc,
                    instance=instance_label,
                    endpoint=f"{host}:{port}",
                    tenants=[],
                )
            ]
        else:
            services_state[svc] = []

    if "shield" not in services_state:
        services_state["shield"] = []

    try:
        registered_projects: list[JsonDict] = get_registered_projects()
    except Exception:
        registered_projects = []

    agent_trace_breakdown = as_json_dict_map(trace_stats.get("by_agent"))
    traces_per_hour_json = json.dumps(
        json_dict_list_as_json(as_json_dict_list(analytics.get("traces_per_hour"))),
        ensure_ascii=False,
    )

    context: TemplateContext = {
        "time_range": time_range,
        "total_agents": total_agents,
        "active_agents": active_agents,
        "total_traces": as_int(trace_stats.get("total")),
        "total_episodes": episode_stats.get("total_episodes", 0),
        "total_knowledge_nodes": as_int(knowledge_stats.get("total")),
        "traces_24h": as_int(analytics.get("traces_24h")),
        "traces_1h": as_int(analytics.get("traces_1h")),
        "avg_timing_ms": as_int(analytics.get("avg_timing_ms")),
        "p95_timing_ms": as_int(analytics.get("p95_timing_ms")),
        "total_tokens": as_int(analytics.get("total_tokens")),
        "tokens_24h_total": as_int(analytics.get("tokens_24h_total")),
        "total_cost": f"{as_float(analytics.get('total_cost')):.4f}",
        "cost_24h_total": f"{as_float(analytics.get('cost_24h_total')):.4f}",
        "unique_sessions": as_int(analytics.get("unique_sessions")),
        "unique_users": as_int(analytics.get("unique_users")),
        "tool_usage": _int_map(analytics.get("tool_usage")),
        "traces_per_hour_json": traces_per_hour_json,
        "security_event_count": as_int(analytics.get("security_event_count")),
        "is_local_mode": is_local,
        "services_state": services_state,
        "registered_projects": registered_projects,
        "trace_by_agent": agent_trace_breakdown,
        "trace_by_graph": _int_map(trace_stats.get("by_graph")),
        "knowledge_by_kind": _int_map(knowledge_stats.get("by_kind")),
        "knowledge_by_source": _int_map(knowledge_stats.get("by_source")),
        "episode_oldest": episode_stats.get("oldest"),
        "episode_newest": episode_stats.get("newest"),
    }
    return render(request, "dashboard/index.html", context)

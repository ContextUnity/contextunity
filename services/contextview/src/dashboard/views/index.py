"""Dashboard index — KPI overview with service breakdown (Brain + Redis)."""

import json
import asyncio

from django.shortcuts import render
from django.conf import settings

from src.contextunity.models import Agent
from src.contextunity.data.brain_client import BrainDataClient
from src.contextunity.data.multi_brain_client import MultiBrainClient
from src.contextunity.data.aggregations import (
    aggregate_executions,
    aggregate_by_service,
    aggregate_by_agent,
)
from src.contextunity.tasks import (
    get_service_health_from_cache,
    get_memory_stats_from_cache,
)


def index(request):
    """Dashboard overview page with KPIs and service breakdown."""
    time_range = request.GET.get("range", "24h")  # 24h, 7d, 30d
    brain_instance = request.GET.get(
        "brain", "all"
    )  # "all", "shared", "tenant_b", etc.

    # Calculate hours
    if time_range == "24h":
        hours = 24
    elif time_range == "7d":
        hours = 168
    elif time_range == "30d":
        hours = 720
    else:
        hours = 24

    # Initialize Brain client(s) (uses shared Redis with Brain/Router)
    redis_url = getattr(settings, "REDIS_URL", settings.CELERY_BROKER_URL)

    # Use MultiBrainClient if multiple brains configured, otherwise single BrainDataClient
    if len(getattr(settings, "BRAIN_CONFIGS", {})) > 1:
        brain_client = MultiBrainClient(
            brain_configs=settings.BRAIN_CONFIGS,
            redis_url=redis_url,
            key_prefix="contextview:cache:",
        )
        brain_instance_param = None if brain_instance == "all" else brain_instance
    else:
        # Single brain - use BrainDataClient for backward compatibility
        brain_endpoint = (
            list(settings.BRAIN_CONFIGS.values())[0]
            if settings.BRAIN_CONFIGS
            else settings.CONTEXT_BRAIN_URL
        )
        brain_client = BrainDataClient(
            brain_endpoint=brain_endpoint,
            redis_url=redis_url,
            key_prefix="contextview:cache:",
        )
        brain_instance_param = None

    # Get data from Brain (async)
    async def get_data():
        if isinstance(brain_client, MultiBrainClient):
            executions = await brain_client.get_agent_executions(
                brain_instance=brain_instance_param,
                hours=hours,
                limit=1000,
            )
        else:
            executions = await brain_client.get_agent_executions(
                hours=hours, limit=1000
            )
        health = await get_service_health_from_cache()
        memory_stats = await get_memory_stats_from_cache()
        return executions, health, memory_stats

    executions, health, memory_stats = asyncio.run(get_data())

    # Aggregate executions
    totals = aggregate_executions(executions)
    services = aggregate_by_service(executions)
    agents = aggregate_by_agent(executions)

    total = totals["total"] or 1
    success_rate = (
        round((totals["completed"] or 0) / total * 100, 1) if total > 0 else 0
    )
    failure_rate = round((totals["failed"] or 0) / total * 100, 1) if total > 0 else 0

    # Agent counts (from Django DB - only config)
    total_agents = Agent.objects.count()
    active_agents = Agent.objects.filter(status="active").count()
    error_agents = Agent.objects.filter(status="error").count()

    # Service health (from cache)
    services_healthy = sum(
        1 for s in health.get("services", []) if s.get("status") == "healthy"
    )
    services_total = len(health.get("services", []))

    # Memory statistics (from cache)
    total_memory_items = sum(
        layer.get("total_items", 0) for layer in memory_stats.get("layers", {}).values()
    )

    # Chart data
    chart_labels = json.dumps([s["service"] for s in services])
    chart_completed = json.dumps([s["completed"] for s in services])
    chart_failed = json.dumps([s["failed"] for s in services])

    # Get available brain instances for filter
    available_brains = (
        list(settings.BRAIN_CONFIGS.keys())
        if hasattr(settings, "BRAIN_CONFIGS") and settings.BRAIN_CONFIGS
        else ["default"]
    )

    context = {
        "totals": totals,
        "success_rate": success_rate,
        "failure_rate": failure_rate,
        "total_agents": total_agents,
        "active_agents": active_agents,
        "error_agents": error_agents,
        "services_healthy": services_healthy,
        "services_total": services_total,
        "total_memory_items": total_memory_items,
        "services": services,
        "agents": agents,
        "time_range": time_range,
        "brain_instance": brain_instance,
        "available_brains": available_brains,
        "chart_labels": chart_labels,
        "chart_completed": chart_completed,
        "chart_failed": chart_failed,
        "avg_duration_ms": round(
            totals["total_duration_ms"] / total if total > 0 else 0
        ),
        "total_tokens": totals["total_tokens"] or 0,
        "total_cost": totals["total_cost"] or 0,
    }
    return render(request, "dashboard/index.html", context)

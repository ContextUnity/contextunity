"""Memory statistics and events views.

Reads memory data directly from Brain's PostgreSQL schema.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int, as_json_dict, as_str
from django.http import HttpResponse
from django.shortcuts import render

from contextunity.view.dashboard.page_types import (
    LayerStatEntry,
    MemoryEventListRow,
    MemoryRecentEventRow,
)
from contextunity.view.data import brain_db
from contextunity.view.data.brain_db.schemas import EpisodeRow, EpisodeStats
from contextunity.view.typing import AuthenticatedHttpRequest, TemplateContext

logger = get_contextunit_logger(__name__)

_TIME_RANGE_LIMITS: dict[str, int] = {"24h": 30, "7d": 50, "30d": 100}


def _episode_event_type(ep: EpisodeRow) -> str:
    meta = as_json_dict(ep.get("metadata"))
    return as_str(meta.get("event_type"), default="episode")


def _tenant_filter(tenant_id: str) -> str | None:
    return tenant_id or None


def memory_stats(request: AuthenticatedHttpRequest) -> HttpResponse:
    """Memory statistics dashboard — episodes, knowledge nodes."""
    layer = as_str(request.GET.get("layer"))
    time_range = as_str(request.GET.get("range"), default="7d")
    tenant_id = as_str(request.GET.get("tenant_id"))
    tenant_filter = _tenant_filter(tenant_id)

    episode_stats: EpisodeStats = brain_db.get_episode_stats(tenant_id=tenant_filter)
    knowledge_stats = brain_db.get_knowledge_stats(tenant_id=tenant_filter)

    limit = _TIME_RANGE_LIMITS.get(time_range, 30)
    episodes = brain_db.get_episodic_events(limit=limit, tenant_id=tenant_filter)
    knowledge_nodes = brain_db.get_knowledge_nodes(limit=50, tenant_id=tenant_filter)

    layer_stats: dict[str, LayerStatEntry] = {
        "episodic": {"total_items": episode_stats.get("total_episodes", 0)},
        "knowledge": {"total_items": as_int(knowledge_stats.get("total"))},
    }

    by_kind = as_json_dict(knowledge_stats.get("by_kind"))
    for kind, count in by_kind.items():
        layer_stats[f"knowledge:{kind}"] = {"total_items": as_int(count)}

    recent_events: list[MemoryRecentEventRow] = []
    layer_lower = layer.lower()
    for ep in episodes:
        ep_type = _episode_event_type(ep)
        if layer and layer_lower not in ep_type.lower():
            continue

        recent_events.append(
            {
                "event_type": ep_type,
                "user_id": as_str(ep.get("user_id")),
                "created_at": ep["created_at"],
                "content": ep["content"],
                "tenant_id": ep["tenant_id"],
            }
        )

    context: TemplateContext = {
        "layer_stats": layer_stats,
        "recent_events": recent_events,
        "event_stats": episode_stats,
        "knowledge_stats": knowledge_stats,
        "knowledge_nodes": knowledge_nodes,
        "tenant_id": tenant_id,
        "layer": layer,
        "time_range": time_range,
    }
    return render(request, "dashboard/memory.html", context)


def memory_events(request: AuthenticatedHttpRequest) -> HttpResponse:
    """Memory events list."""
    tenant_id = as_str(request.GET.get("tenant_id"))
    data_type = as_str(request.GET.get("data_type"))
    subagent_id = as_str(request.GET.get("subagent_id"))
    tenant_filter = _tenant_filter(tenant_id)

    episodes = brain_db.get_episodic_events(limit=100, tenant_id=tenant_filter)

    events: list[MemoryEventListRow] = []
    data_type_lower = data_type.lower()
    for ep in episodes:
        ep_type = _episode_event_type(ep)
        user_id = as_str(ep.get("user_id"))

        if data_type and data_type_lower not in ep_type.lower():
            continue
        if subagent_id and subagent_id not in user_id:
            continue

        events.append(
            {
                "data_type": ep_type,
                "user_id": user_id,
                "tenant_id": ep["tenant_id"],
                "created_at": ep["created_at"],
                "content": ep["content"],
            }
        )

    context: TemplateContext = {
        "events": events,
        "tenant_id": tenant_id,
        "data_type": data_type,
        "subagent_id": subagent_id,
    }
    return render(request, "dashboard/memory_events.html", context)

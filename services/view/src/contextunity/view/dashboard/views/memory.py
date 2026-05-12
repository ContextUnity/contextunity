"""Memory statistics and events views.

Reads memory data directly from Brain's PostgreSQL schema.
"""

from contextunity.core import get_contextunit_logger
from django.shortcuts import render

from contextunity.view.data import brain_db

logger = get_contextunit_logger(__name__)


def memory_stats(request):
    """Memory statistics dashboard — episodes, knowledge nodes."""
    layer = request.GET.get("layer", "")
    time_range = request.GET.get("range", "7d")
    tenant_id = request.GET.get("tenant_id", "")

    # Episode stats
    episode_stats = brain_db.get_episode_stats(tenant_id=tenant_id or None)

    # Knowledge stats
    knowledge_stats = brain_db.get_knowledge_stats(tenant_id=tenant_id or None)

    # Recent episodes
    limit = {"24h": 30, "7d": 50, "30d": 100}.get(time_range, 30)
    episodes = brain_db.get_episodic_events(limit=limit, tenant_id=tenant_id or None)

    # Knowledge nodes
    knowledge_nodes = brain_db.get_knowledge_nodes(limit=50, tenant_id=tenant_id or None)

    # Build layer stats from real data
    layer_stats = {
        "episodic": {"total_items": episode_stats.get("total_episodes", 0)},
        "knowledge": {"total_items": knowledge_stats.get("total", 0)},
    }

    # Add kind breakdown to knowledge
    for kind, count in knowledge_stats.get("by_kind", {}).items():
        layer_stats[f"knowledge:{kind}"] = {"total_items": count}

    # Format recent events for template
    recent_events = []
    for ep in episodes:
        meta = ep.get("metadata") or {}
        ep_type = meta.get("event_type", "episode")

        if layer and layer.lower() not in ep_type.lower():
            continue

        recent_events.append(
            {
                "event_type": ep_type,
                "user_id": ep.get("user_id", ""),
                "created_at": ep.get("created_at", ""),
                "content": ep.get("content", ""),
                "tenant_id": ep.get("tenant_id", ""),
            }
        )

    context = {
        "layer_stats": layer_stats,
        "recent_events": recent_events,
        "event_stats": episode_stats,
        "knowledge_stats": knowledge_stats,
        "knowledge_nodes": knowledge_nodes,
        "tenant_id": request.GET.get("tenant_id", ""),
        "layer": layer,
        "time_range": time_range,
    }
    return render(request, "dashboard/memory.html", context)


def memory_events(request):
    """Memory events list."""
    tenant_id = request.GET.get("tenant_id", "")
    data_type = request.GET.get("data_type", "")
    subagent_id = request.GET.get("subagent_id", "")

    episodes = brain_db.get_episodic_events(limit=100, tenant_id=tenant_id or None)

    events = []
    for ep in episodes:
        meta = ep.get("metadata") or {}
        ep_type = meta.get("event_type", "episode")
        user_id = ep.get("user_id", "")

        if data_type and data_type.lower() not in ep_type.lower():
            continue
        if subagent_id and subagent_id not in user_id:
            continue

        events.append(
            {
                "data_type": ep_type,
                "user_id": user_id,
                "tenant_id": ep.get("tenant_id", ""),
                "created_at": ep.get("created_at", ""),
                "content": ep.get("content", ""),
            }
        )

    context = {
        "events": events,
        "tenant_id": tenant_id,
        "data_type": data_type,
        "subagent_id": subagent_id,
    }
    return render(request, "dashboard/memory_events.html", context)

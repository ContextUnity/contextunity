"""Event views — episodic events from Brain.

Reads event data directly from Brain's PostgreSQL schema.
"""

from contextunity.core import get_context_unit_logger
from django.shortcuts import render

from contextunity.view.data import brain_db

logger = get_context_unit_logger(__name__)


def events_search(request):
    """Search episodic events from Brain."""
    agent_id_filter = request.GET.get("agent_id", "")
    event_type = request.GET.get("event_type", "")
    time_range = request.GET.get("range", "24h")

    limit = {"24h": 50, "7d": 100, "30d": 200}.get(time_range, 50)
    raw_events = brain_db.get_episodic_events(limit=limit)

    # Apply filters
    agent_events = []
    memory_events = []

    for ep in raw_events:
        meta = ep.get("metadata") or {}
        ep_type = meta.get("event_type", "episode")
        user_id = ep.get("user_id", "")

        if agent_id_filter and agent_id_filter not in user_id:
            continue
        if event_type and event_type.lower() not in ep_type.lower():
            continue

        item = {
            "id": ep.get("id", ""),
            "event_type": ep_type,
            "agent_id": user_id,
            "created_at": ep.get("created_at", ""),
            "content": ep.get("content", ""),
            "trace_id": meta.get("trace_id", ""),
            "session_id": ep.get("session_id", ""),
        }

        if ep_type in ("agent_execution", "agent_event", "tool_call", "error"):
            agent_events.append(item)
        else:
            memory_events.append(item)

    context = {
        "agent_events": agent_events,
        "memory_events": memory_events,
        "event_type": event_type,
        "agent_id": agent_id_filter,
        "trace_id": request.GET.get("trace_id", ""),
        "session_id": request.GET.get("session_id", ""),
        "tenant_id": request.GET.get("tenant_id", ""),
        "search_query": request.GET.get("q", ""),
        "time_range": time_range,
        "total_events": len(agent_events) + len(memory_events),
    }
    return render(request, "dashboard/events.html", context)


def event_detail(request, event_id):
    """Event detail. Reads from Brain episodic_events."""
    event = None
    raw_events = brain_db.get_episodic_events(limit=500)
    for ep in raw_events:
        if ep.get("id") == event_id:
            meta = ep.get("metadata") or {}
            event = {
                "id": ep.get("id"),
                "event_type": meta.get("event_type", "episode"),
                "agent_id": ep.get("user_id", ""),
                "trace_id": meta.get("trace_id", ""),
                "session_id": ep.get("session_id", ""),
                "created_at": ep.get("created_at", ""),
                "content": ep.get("content", ""),
                "metadata": meta,
            }
            break

    context = {
        "event": event,
        "event_id": event_id,
    }
    return render(request, "dashboard/event_detail.html", context)

"""Event views — episodic events from Brain.

Reads event data directly from Brain's PostgreSQL schema.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_json_dict, as_str
from django.http import HttpResponse
from django.shortcuts import render

from contextunity.view.dashboard.page_types import EventDetailRow, EventSearchRow
from contextunity.view.data import brain_db
from contextunity.view.data.brain_db.schemas import EpisodeRow
from contextunity.view.typing import AuthenticatedHttpRequest, TemplateContext

logger = get_contextunit_logger(__name__)

_TIME_RANGE_LIMITS: dict[str, int] = {"24h": 50, "7d": 100, "30d": 200}
_AGENT_EVENT_TYPES = frozenset({"agent_execution", "agent_event", "tool_call", "error"})


def _episode_event_type(ep: EpisodeRow) -> str:
    meta = as_json_dict(ep.get("metadata"))
    return as_str(meta.get("event_type"), default="episode")


def events_search(request: AuthenticatedHttpRequest) -> HttpResponse:
    """Search episodic events from Brain."""
    agent_id_filter = as_str(request.GET.get("agent_id"))
    event_type = as_str(request.GET.get("event_type"))
    time_range = as_str(request.GET.get("range"), default="24h")

    limit = _TIME_RANGE_LIMITS.get(time_range, 50)
    raw_events = brain_db.get_episodic_events(limit=limit)

    agent_events: list[EventSearchRow] = []
    memory_events: list[EventSearchRow] = []
    event_type_lower = event_type.lower()

    for ep in raw_events:
        meta = as_json_dict(ep.get("metadata"))
        ep_type = _episode_event_type(ep)
        user_id = as_str(ep.get("user_id"))

        if agent_id_filter and agent_id_filter not in user_id:
            continue
        if event_type and event_type_lower not in ep_type.lower():
            continue

        item: EventSearchRow = {
            "id": ep["id"],
            "event_type": ep_type,
            "agent_id": user_id,
            "created_at": ep["created_at"],
            "content": ep["content"],
            "trace_id": as_str(meta.get("trace_id")),
            "session_id": ep["session_id"],
        }

        if ep_type in _AGENT_EVENT_TYPES:
            agent_events.append(item)
        else:
            memory_events.append(item)

    context: TemplateContext = {
        "agent_events": agent_events,
        "memory_events": memory_events,
        "event_type": event_type,
        "agent_id": agent_id_filter,
        "trace_id": as_str(request.GET.get("trace_id")),
        "session_id": as_str(request.GET.get("session_id")),
        "tenant_id": as_str(request.GET.get("tenant_id")),
        "search_query": as_str(request.GET.get("q")),
        "time_range": time_range,
        "total_events": len(agent_events) + len(memory_events),
    }
    return render(request, "dashboard/events.html", context)


def event_detail(request: AuthenticatedHttpRequest, event_id: str) -> HttpResponse:
    """Event detail. Reads from Brain episodic_events."""
    event: EventDetailRow | None = None
    raw_events = brain_db.get_episodic_events(limit=500)
    for ep in raw_events:
        if ep["id"] != event_id:
            continue
        meta = as_json_dict(ep.get("metadata"))
        event = {
            "id": ep["id"],
            "event_type": _episode_event_type(ep),
            "agent_id": as_str(ep.get("user_id")),
            "trace_id": as_str(meta.get("trace_id")),
            "session_id": ep["session_id"],
            "created_at": ep["created_at"],
            "content": ep["content"],
            "metadata": meta,
        }
        break

    context: TemplateContext = {
        "event": event,
        "event_id": event_id,
    }
    return render(request, "dashboard/event_detail.html", context)

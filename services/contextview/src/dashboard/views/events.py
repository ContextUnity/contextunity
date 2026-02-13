"""Event search and detail views."""

from datetime import datetime, timedelta

from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.core.paginator import Paginator

from src.contextunity.models import AgentEvent, MemoryEvent


def events_search(request):
    """Search events with filters."""
    # Filters
    event_type = request.GET.get("event_type", "")
    agent_id = request.GET.get("agent_id", "")
    trace_id = request.GET.get("trace_id", "")
    session_id = request.GET.get("session_id", "")
    tenant_id = request.GET.get("tenant_id", "")
    search_query = request.GET.get("q", "")
    
    # Time range
    time_range = request.GET.get("range", "24h")
    now = datetime.now()
    if time_range == "24h":
        time_start = now - timedelta(hours=24)
    elif time_range == "7d":
        time_start = now - timedelta(days=7)
    elif time_range == "30d":
        time_start = now - timedelta(days=30)
    else:
        time_start = now - timedelta(hours=24)
    
    # Query agent events
    agent_events_qs = AgentEvent.objects.filter(created_at__gte=time_start)
    
    if event_type:
        agent_events_qs = agent_events_qs.filter(event_type=event_type)
    if agent_id:
        agent_events_qs = agent_events_qs.filter(execution__agent__agent_id=agent_id)
    if trace_id:
        agent_events_qs = agent_events_qs.filter(execution__trace_id=trace_id)
    if session_id:
        agent_events_qs = agent_events_qs.filter(execution__session_id=session_id)
    if tenant_id:
        agent_events_qs = agent_events_qs.filter(execution__tenant_id=tenant_id)
    if search_query:
        agent_events_qs = agent_events_qs.filter(
            Q(step_name__icontains=search_query) |
            Q(data__icontains=search_query)
        )
    
    # Query memory events
    memory_events_qs = MemoryEvent.objects.filter(created_at__gte=time_start)
    
    if trace_id:
        memory_events_qs = memory_events_qs.filter(trace_id=trace_id)
    if session_id:
        memory_events_qs = memory_events_qs.filter(session_id=session_id)
    if tenant_id:
        memory_events_qs = memory_events_qs.filter(tenant_id=tenant_id)
    if search_query:
        memory_events_qs = memory_events_qs.filter(content__icontains=search_query)
    
    # Paginate
    agent_events = agent_events_qs.order_by("-created_at")[:100]
    memory_events = memory_events_qs.order_by("-created_at")[:100]
    
    context = {
        "agent_events": agent_events,
        "memory_events": memory_events,
        "event_type": event_type,
        "agent_id": agent_id,
        "trace_id": trace_id,
        "session_id": session_id,
        "tenant_id": tenant_id,
        "search_query": search_query,
        "time_range": time_range,
    }
    return render(request, "dashboard/events.html", context)


def event_detail(request, event_id):
    """Event detail view."""
    # Try agent event first
    try:
        event = get_object_or_404(AgentEvent, event_id=event_id)
        event_type = "agent"
    except:
        # Try memory event
        event = get_object_or_404(MemoryEvent, episode_id=event_id)
        event_type = "memory"
    
    context = {
        "event": event,
        "event_type": event_type,
    }
    return render(request, "dashboard/event_detail.html", context)

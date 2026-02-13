"""Trace views — trace search and detail."""

from datetime import datetime, timedelta

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render

from src.contextunity.models import Trace, AgentExecution, AgentEvent


def traces_search(request):
    """Search traces with filters."""
    service = request.GET.get("service", "")
    status = request.GET.get("status", "")
    tenant_id = request.GET.get("tenant_id", "")
    session_id = request.GET.get("session_id", "")
    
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
    
    traces_qs = Trace.objects.filter(started_at__gte=time_start)
    
    if service:
        traces_qs = traces_qs.filter(service=service)
    if status:
        traces_qs = traces_qs.filter(status=status)
    if tenant_id:
        traces_qs = traces_qs.filter(tenant_id=tenant_id)
    if session_id:
        traces_qs = traces_qs.filter(session_id=session_id)
    
    traces = traces_qs.order_by("-started_at")[:100]
    
    context = {
        "traces": traces,
        "service": service,
        "status": status,
        "tenant_id": tenant_id,
        "session_id": session_id,
        "time_range": time_range,
    }
    return render(request, "dashboard/traces.html", context)


def trace_detail(request, trace_id):
    """Trace detail view with full execution chain."""
    trace = get_object_or_404(Trace, trace_id=trace_id)
    
    # Get all executions for this trace
    executions = AgentExecution.objects.filter(trace_id=trace_id).order_by("started_at")
    
    # Get all events for these executions
    events = AgentEvent.objects.filter(
        execution__trace_id=trace_id
    ).order_by("created_at")
    
    # Build execution tree
    execution_tree = []
    for execution in executions:
        execution_events = [e for e in events if e.execution_id == execution.execution_id]
        execution_tree.append({
            "execution": execution,
            "events": execution_events,
        })
    
    context = {
        "trace": trace,
        "executions": executions,
        "events": events,
        "execution_tree": execution_tree,
    }
    return render(request, "dashboard/trace_detail.html", context)

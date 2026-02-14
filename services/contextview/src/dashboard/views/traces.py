"""Trace views — trace search and detail.

Reads trace data directly from Brain's PostgreSQL schema.
"""

import logging

from django.shortcuts import render

from src.contextunity.data import brain_db

logger = logging.getLogger(__name__)


def traces_search(request):
    """Search traces from Brain agent_traces table."""
    service = request.GET.get("service", "")
    agent_id_filter = request.GET.get("agent_id", "")
    tenant_filter = request.GET.get("tenant_id", "")
    time_range = request.GET.get("range", "24h")

    limit = {"24h": 50, "7d": 100, "30d": 200}.get(time_range, 50)

    # Push filters into SQL for efficiency and tenant isolation
    raw_traces = brain_db.get_traces(
        limit=limit,
        tenant_id=tenant_filter or None,
        agent_id=agent_id_filter or None,
    )

    # Enrich for display
    traces = []
    for t in raw_traces:
        if service and service.lower() not in (t.get("agent_id") or "").lower():
            continue
        t["short_id"] = str(t.get("id", ""))[:12] + "…"
        tools = t.get("tool_calls") or []
        t["tool_count"] = len(tools) if isinstance(tools, list) else 0

        # Pre-compute duration color class (Django templates can't do > comparisons)
        ms = t.get("timing_ms") or 0
        if ms > 30000:
            t["duration_class"] = "text-amber-400"
        elif ms > 10000:
            t["duration_class"] = "text-yellow-400"
        else:
            t["duration_class"] = "text-emerald-400"

        # Pre-compute tokens display string
        tu = t.get("token_usage") or {}
        inp = int(tu.get("input_tokens") or 0)
        out = int(tu.get("output_tokens") or 0)
        t["tokens_display"] = f"{inp}/{out}" if (inp or out) else ""

        traces.append(t)

    # Get lists of unique values for filter dropdowns
    all_traces = brain_db.get_traces(limit=200)
    agent_ids = sorted({t.get("agent_id", "") for t in all_traces if t.get("agent_id")})
    tenant_ids = sorted({t.get("tenant_id", "") for t in all_traces if t.get("tenant_id")})

    context = {
        "traces": traces,
        "service": service,
        "status": request.GET.get("status", ""),
        "tenant_id": tenant_filter,
        "session_id": request.GET.get("session_id", ""),
        "time_range": time_range,
        "agent_ids": agent_ids,
        "tenant_ids": tenant_ids,
        "total_traces": len(traces),
    }
    return render(request, "dashboard/traces.html", context)


def trace_detail(request, trace_id):
    """Trace detail view."""
    trace = brain_db.get_trace_by_id(trace_id)

    if trace:
        # Pre-compute duration color class
        ms = trace.get("timing_ms") or 0
        if ms > 30000:
            trace["duration_class"] = "text-amber-400"
        elif ms > 10000:
            trace["duration_class"] = "text-yellow-400"
        else:
            trace["duration_class"] = "text-emerald-400"

        # Ensure token_usage values are ints (DB stores as float in jsonb)
        tu = trace.get("token_usage") or {}
        tu["input_tokens"] = int(tu.get("input_tokens") or 0)
        tu["output_tokens"] = int(tu.get("output_tokens") or 0)
        tu["total_tokens"] = tu["input_tokens"] + tu["output_tokens"]
        trace["token_usage"] = tu

    context = {
        "trace": trace,
        "trace_id": trace_id,
    }
    return render(request, "dashboard/trace_detail.html", context)

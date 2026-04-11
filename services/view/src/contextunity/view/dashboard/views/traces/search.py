"""Trace search view."""

from contextunity.core import get_contextunit_logger
from django.shortcuts import render

from contextunity.view.data import brain_db

logger = get_contextunit_logger(__name__)


def traces_search(request):
    """Search traces from Brain agent_traces table."""
    service = request.GET.get("service", "")
    agent_id_filter = request.GET.get("agent_id", "")
    tenant_filter = request.GET.get("tenant_id", "")
    graph_filter = request.GET.get("graph_name", "")
    user_filter = request.GET.get("user_id", "")
    session_filter = request.GET.get("session_id", "")
    time_range = request.GET.get("range", "7d")

    limit = {"1h": 50, "6h": 50, "24h": 100, "7d": 200, "30d": 500}.get(time_range, 100)

    raw_traces = brain_db.get_traces(
        limit=limit,
        tenant_id=tenant_filter or None,
        agent_id=agent_id_filter or None,
        graph_name=graph_filter or None,
        user_id=user_filter or None,
        session_id=session_filter or None,
        time_range=time_range,
    )

    # Enrich for display
    traces = []
    for t in raw_traces:
        if service and service.lower() not in (t.get("agent_id") or "").lower():
            continue
        t["short_id"] = str(t.get("id", ""))[:12] + "…"
        tools = t.get("tool_calls") or []
        t["tool_count"] = len(tools) if isinstance(tools, list) else 0

        # Pre-compute duration color class
        ms = t.get("timing_ms") or 0
        if ms > 30000:
            t["duration_class"] = "cu-badge-rose"
        elif ms > 10000:
            t["duration_class"] = "cu-badge-amber"
        elif ms > 3000:
            t["duration_class"] = "cu-badge-slate"
        else:
            t["duration_class"] = "cu-badge-emerald"

        # Pre-compute tokens display
        tu = t.get("token_usage") or {}
        inp = int(tu.get("input_tokens") or 0)
        out = int(tu.get("output_tokens") or 0)
        total = inp + out

        meta = t.get("metadata") or {}
        model_key = meta.get("model_key", "")

        t["tokens_display"] = f"{total:,}" if total else ""
        t["tokens_detail"] = f"{inp:,} in / {out:,} out" if total and (inp or out) else ""

        # Cost estimation
        cost = float(tu.get("total_cost") or 0.0)
        if cost <= 0:
            cost = brain_db.estimate_trace_cost(t)
        t["cost_usd"] = f"{cost:.6f}"

        t["model_key"] = model_key
        t["platform"] = meta.get("platform", "")
        t["iterations"] = meta.get("iterations", 0)

        # Agent display name (contextmed:dispatcher -> Dispatcher)
        agent_id = t.get("agent_id", "")
        t["agent_display"] = (
            agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
        )

        # Graph shorter display name
        graph_name = t.get("graph_name", "")
        t["graph_display"] = graph_name.split(":")[-1] if ":" in graph_name else graph_name

        # Tool names summary
        tool_names = [tc.get("tool", "") for tc in tools if tc.get("tool")]
        t["tool_summary"] = ", ".join(tool_names[:3])
        if len(tool_names) > 3:
            t["tool_summary"] += f" +{len(tool_names) - 3}"

        traces.append(t)

    # Get filter options (efficient single query)
    filter_opts = brain_db.get_filter_options()

    context = {
        "traces": traces,
        "service": service,
        "agent_id": agent_id_filter,
        "tenant_id": tenant_filter,
        "graph_name": graph_filter,
        "user_id": user_filter,
        "session_id": session_filter,
        "time_range": time_range,
        "total_traces": len(traces),
        # Dropdown options
        "agent_ids": filter_opts.get("agent_ids", []),
        "tenant_ids": filter_opts.get("tenant_ids", []),
        "graph_names": filter_opts.get("graph_names", []),
        "user_ids": filter_opts.get("user_ids", []),
    }
    return render(request, "dashboard/traces.html", context)

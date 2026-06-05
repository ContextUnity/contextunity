"""Trace search view."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import (
    as_float,
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_str,
)
from contextunity.core.types import JsonDict
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from contextunity.view.data import brain_db
from contextunity.view.typing import TemplateContext

logger = get_contextunit_logger(__name__)

_LIMIT_BY_RANGE: dict[str, int] = {
    "1h": 50,
    "6h": 50,
    "24h": 100,
    "7d": 200,
    "30d": 500,
}


def _enrich_trace_for_display(trace: JsonDict, service: str) -> bool:
    """Mutate trace with display fields. Return False to skip the row."""
    agent_id = as_str(trace.get("agent_id"))
    if service and service.lower() not in agent_id.lower():
        return False

    trace["short_id"] = as_str(trace.get("id"))[:12] + "…"
    tools = as_json_dict_list(trace.get("tool_calls"))
    trace["tool_count"] = len(tools)

    ms = as_int(trace.get("timing_ms"))
    if ms > 30000:
        trace["duration_class"] = "cu-badge-rose"
    elif ms > 10000:
        trace["duration_class"] = "cu-badge-amber"
    elif ms > 3000:
        trace["duration_class"] = "cu-badge-slate"
    else:
        trace["duration_class"] = "cu-badge-emerald"

    tu = as_json_dict(trace.get("token_usage"))
    inp = as_int(tu.get("input_tokens"))
    out = as_int(tu.get("output_tokens"))
    total = inp + out

    meta = as_json_dict(trace.get("metadata"))
    model_key = as_str(meta.get("model_key"))

    trace["tokens_display"] = f"{total:,}" if total else ""
    trace["tokens_detail"] = f"{inp:,} in / {out:,} out" if total and (inp or out) else ""

    cost = as_float(tu.get("total_cost"))
    if cost <= 0:
        cost = brain_db.estimate_trace_cost(trace)
    trace["cost_usd"] = f"{cost:.6f}"

    trace["model_key"] = model_key
    trace["platform"] = as_str(meta.get("platform"))
    trace["iterations"] = as_int(meta.get("iterations"))

    trace["agent_display"] = (
        agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
    )

    graph_name = as_str(trace.get("graph_name"))
    trace["graph_display"] = graph_name.split(":")[-1] if ":" in graph_name else graph_name

    tool_names = [as_str(tc.get("tool")) for tc in tools if as_str(tc.get("tool"))]
    tool_summary = ", ".join(tool_names[:3])
    if len(tool_names) > 3:
        tool_summary += f" +{len(tool_names) - 3}"
    trace["tool_summary"] = tool_summary

    return True


def traces_search(request: HttpRequest) -> HttpResponse:
    """Search traces from Brain agent_traces table."""
    service = as_str(request.GET.get("service"))
    agent_id_filter = as_str(request.GET.get("agent_id"))
    tenant_filter = as_str(request.GET.get("tenant_id"))
    graph_filter = as_str(request.GET.get("graph_name"))
    user_filter = as_str(request.GET.get("user_id"))
    session_filter = as_str(request.GET.get("session_id"))
    time_range = as_str(request.GET.get("range"), default="7d")

    limit = _LIMIT_BY_RANGE.get(time_range, 100)

    raw_traces = brain_db.get_traces(
        limit=limit,
        tenant_id=tenant_filter or None,
        agent_id=agent_id_filter or None,
        graph_name=graph_filter or None,
        user_id=user_filter or None,
        session_id=session_filter or None,
        time_range=time_range,
    )

    traces: list[JsonDict] = []
    for trace in raw_traces:
        if _enrich_trace_for_display(trace, service):
            traces.append(trace)

    filter_opts = brain_db.get_filter_options()

    context: TemplateContext = {
        "traces": traces,
        "service": service,
        "agent_id": agent_id_filter,
        "tenant_id": tenant_filter,
        "graph_name": graph_filter,
        "user_id": user_filter,
        "session_id": session_filter,
        "time_range": time_range,
        "total_traces": len(traces),
        "agent_ids": filter_opts.get("agent_ids", []),
        "tenant_ids": filter_opts.get("tenant_ids", []),
        "graph_names": filter_opts.get("graph_names", []),
        "user_ids": filter_opts.get("user_ids", []),
    }
    return render(request, "dashboard/traces.html", context)

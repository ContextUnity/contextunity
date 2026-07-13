"""ContextForge dashboard page context builders.

Each function returns a context dict for a template.
Builders are async; dependencies are injectable (None → construct lazily).
On any exception the original stub dict is returned unchanged (graceful degradation).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_float, as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.types import JsonDict, is_object_list

from contextunity.forge.dashboard.context_types import (
    AgentDetailContext,
    AgentHierarchyContext,
    AgentsListContext,
    ChartDataPayload,
    EventDetailContext,
    EventsSearchContext,
    IndexContext,
    MemoryEventsContext,
    MemoryStatsContext,
    TraceDetailContext,
    TracesSearchContext,
)

if TYPE_CHECKING:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.forge.store.agents import AgentStore

logger = get_contextunit_logger(__name__)

DEFAULT_TRACE_TIME_RANGE = "30d"


_TOKEN_RELOGIN_HINT = (
    "operator token expired or revoked — run `contextunity local auth login` and reload"
)


def _log_builder_fallback(builder: str, exc: BaseException) -> str | None:
    """Log a builder fallback concisely (no traceback).

    Returns a short user-facing hint for auth/expiry failures so the page can
    surface it instead of a blank fallback; ``None`` for ordinary failures.
    """
    from contextunity.core.exceptions import PlatformServiceError, SecurityError

    msg = str(exc)
    if isinstance(exc, (PlatformServiceError, SecurityError)) and (
        "UNAUTHENTICATED" in msg or "token expired" in msg or "token revoked" in msg
    ):
        logger.warning("%s: %s", builder, _TOKEN_RELOGIN_HINT)
        return _TOKEN_RELOGIN_HINT
    logger.warning("%s: unavailable (%s: %s)", builder, type(exc).__name__, exc)
    return None


_TRACE_RANGE_HOURS: dict[str, int] = {
    "1h": 1,
    "6h": 6,
    "24h": 24,
    "7d": 24 * 7,
    "30d": 24 * 30,
}


def _hours_for_time_range(time_range: str) -> int | None:
    """Map dashboard range token to Brain ``hours`` filter (``None`` = no time limit)."""
    key = time_range.strip()
    if not key or key == "all":
        return None
    return _TRACE_RANGE_HOURS.get(key)


def _string_list(raw: object) -> list[str]:
    values: list[str] = []
    if not is_object_list(raw):
        return values
    for item in raw:
        text = as_str(item)
        if text:
            values.append(text)
    return values


# ---------------------------------------------------------------------------
# Trace-list helper (ported from Django traces/search.py _enrich_trace_for_display)
# ---------------------------------------------------------------------------


def _enrich_trace_for_display(trace: JsonDict, service: str) -> bool:
    """Mutate trace with display fields. Return False to skip the row."""
    agent_id = as_str(trace.get("agent_id"))
    if service and service.lower() not in agent_id.lower():
        return False

    trace["short_id"] = as_str(trace.get("id"))[:12] + "…"
    tools = as_json_dict_list(trace.get("tool_calls"))
    trace["tool_count"] = len(tools)

    ms = as_int(trace.get("timing_ms"))
    if ms > 30_000:
        trace["duration_class"] = "cu-badge-rose"
    elif ms > 10_000:
        trace["duration_class"] = "cu-badge-amber"
    elif ms > 3_000:
        trace["duration_class"] = "cu-badge-slate"
    else:
        trace["duration_class"] = "cu-badge-emerald"

    from contextunity.forge.dashboard.pages.tokens import apply_resolved_tokens_to_trace

    apply_resolved_tokens_to_trace(trace)
    tu = as_json_dict(trace.get("token_usage"))

    meta = as_json_dict(trace.get("metadata"))
    model_key = as_str(meta.get("model_key"))

    cost = as_float(tu.get("total_cost"))
    if cost <= 0:
        from contextunity.forge.dashboard.pages.cost import estimate_trace_cost

        cost = estimate_trace_cost(trace)
    trace["cost_usd"] = f"{cost:.6f}"

    trace["model_key"] = model_key
    trace["platform"] = as_str(meta.get("platform"))
    trace["iterations"] = as_int(meta.get("iterations"))

    trace["agent_display"] = (
        agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
    )

    graph_name = as_str(trace.get("graph_name"))
    trace["graph_display"] = graph_name.split(":")[-1] if ":" in graph_name else graph_name

    from contextunity.forge.dashboard.filters import format_ms

    if ms:
        trace["duration_display"] = format_ms(ms)
    else:
        trace["duration_display"] = "—"

    tool_names = [as_str(tc.get("tool")) for tc in tools if as_str(tc.get("tool"))]
    tool_summary = ", ".join(tool_names[:3])
    if len(tool_names) > 3:
        tool_summary += f" +{len(tool_names) - 3}"
    trace["tool_summary"] = tool_summary

    return True


# ---------------------------------------------------------------------------
# Event-type helpers (ported from Django events.py)
# ---------------------------------------------------------------------------

_AGENT_EVENT_TYPES = frozenset({"agent_execution", "agent_event", "tool_call", "error"})


def _episode_event_type(ep: JsonDict) -> str:
    meta = as_json_dict(ep.get("metadata"))
    return as_str(meta.get("event_type"), default="episode")


# ---------------------------------------------------------------------------
# index_context
# ---------------------------------------------------------------------------


async def index_context(
    *,
    tenant_id: str = "",
    client: "BrainAdminClient | None" = None,  # noqa: F821
    store: "AgentStore | None" = None,  # noqa: F821
) -> IndexContext:
    """Dashboard index page context."""
    ctx: IndexContext = {
        "title": "Forge",
        "active_nav": "index",
        "is_local_mode": False,
        "tenant_id": tenant_id,
        "total_agents": 0,
        "active_agents": 0,
        "total_traces": 0,
        "traces_24h": 0,
        "traces_1h": 0,
        "total_episodes": 0,
        "total_cells": 0,
        "tokens_24h_total": 0,
        "total_tokens": 0,
        "avg_timing_ms": 0,
        "p95_timing_ms": 0,
        "total_cost": "0.0000",
        "cost_24h_total": "0.0000",
        "unique_sessions": 0,
        "unique_users": 0,
        "security_event_count": 0,
        "traces_per_hour_json": "[]",
        "trace_by_agent": {},
        "tool_usage": {},
        "knowledge_by_kind": {},
        "services_state": {},
        # TODO: needs trace-stats / knowledge-stats breakdown RPCs
        "trace_by_graph": {},
    }

    try:
        from contextunity.forge.store.agents import default_store

        _store = store or default_store()
        ctx["total_agents"] = _store.count()
        ctx["active_agents"] = _store.count(status="active")
    except Exception as exc:
        _log_builder_fallback("index_context:store", exc)

    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            analytics = await c.get_analytics_summary(tenant_id=tenant_id or None)
            ctx["total_traces"] = as_int(analytics.get("total_traces"))
            ctx["traces_24h"] = as_int(analytics.get("traces_24h"))
            ctx["traces_1h"] = as_int(analytics.get("traces_1h"))
            ctx["avg_timing_ms"] = as_int(analytics.get("avg_timing_ms"))
            ctx["p95_timing_ms"] = as_int(analytics.get("p95_timing_ms"))
            ctx["total_tokens"] = as_int(analytics.get("total_tokens"))
            ctx["tokens_24h_total"] = as_int(analytics.get("tokens_24h_total"))
            ctx["unique_sessions"] = as_int(analytics.get("unique_sessions"))
            ctx["unique_users"] = as_int(analytics.get("unique_users"))
            ctx["security_event_count"] = as_int(analytics.get("security_event_count"))
            ctx["total_cost"] = f"{as_float(analytics.get('total_cost')):.4f}"
            ctx["cost_24h_total"] = f"{as_float(analytics.get('cost_24h_total')):.4f}"
            ctx["tool_usage"] = {
                key: as_int(value)
                for key, value in as_json_dict(analytics.get("tool_usage")).items()
            }
            ctx["traces_per_hour_json"] = json.dumps(
                analytics.get("traces_per_hour") or [], ensure_ascii=False
            )

            mem = await c.admin_get_memory_layer_stats(tenant_id=tenant_id or None)
            ctx["total_episodes"] = as_int(as_json_dict(mem.get("episodic_events")).get("count"))
            ctx["total_cells"] = as_int(as_json_dict(mem.get("cells")).get("count"))
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("index_context:brain", exc)

    return ctx


# ---------------------------------------------------------------------------
# agents_list_context
# ---------------------------------------------------------------------------


async def agents_list_context(*, store: "AgentStore | None" = None) -> AgentsListContext:
    """Agents list page context."""
    ctx: AgentsListContext = {
        "active_nav": "agents",
        "agents": [],
        "tenants": [],
        "tenant_filter": "",
        "status_filter": "",
    }
    try:
        from contextunity.forge.store.agents import default_store

        _store = store or default_store()
        ctx["agents"] = _store.list()
        ctx["tenants"] = _store.tenants()
    except Exception as exc:
        _log_builder_fallback("agents_list_context:store", exc)
    return ctx


# ---------------------------------------------------------------------------
# agent_detail_context
# ---------------------------------------------------------------------------


async def agent_detail_context(
    pk: int,
    *,
    store: "AgentStore | None" = None,  # noqa: F821
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> AgentDetailContext:
    """Agent detail page context."""
    ctx: AgentDetailContext = {
        "active_nav": "agents",
        "agent_id": pk,
        "agent": None,
        "executions": [],
        "stats": {
            "total": 0,
            "completed": 0,
            "failed": 0,
            "total_tokens": 0,
            "avg_duration_ms": 0,
        },
    }
    try:
        from contextunity.forge.dashboard.pages.agent_traces import (
            build_agent_executions,
            build_agent_stats,
            filter_traces_for_agent,
        )
        from contextunity.forge.data.brain_admin_client import BrainAdminClient
        from contextunity.forge.store.agents import default_store

        _store = store or default_store()
        agent = _store.get(str(pk))
        ctx["agent"] = agent
        if agent is None:
            return ctx

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            res = await c.admin_search_traces(limit=200)
            raw_traces: list[JsonDict] = as_json_dict_list(res.get("traces"))
            agent_traces = filter_traces_for_agent(agent.agent_id, raw_traces)
            ctx["executions"] = build_agent_executions(agent_traces)
            ctx["stats"] = build_agent_stats(agent, agent_traces)
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("agent_detail_context:store", exc)
    return ctx


# ---------------------------------------------------------------------------
# agent_hierarchy_context
# ---------------------------------------------------------------------------


async def agent_hierarchy_context(
    trace_id: str | None = None,
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> AgentHierarchyContext:
    """Agent hierarchy visualization page context."""
    empty_hierarchy: JsonDict = {"tree": [], "nodes": [], "edges": []}
    ctx: AgentHierarchyContext = {
        "active_nav": "agents",
        "trace_id": trace_id,
        "total_events": 0,
        "hierarchy": empty_hierarchy,
        "hierarchy_json": json.dumps(empty_hierarchy),
    }
    resolved = as_str(trace_id)
    if not resolved:
        return ctx

    try:
        from contextunity.forge.dashboard.pages.agent_traces import filter_traces_for_hierarchy
        from contextunity.forge.dashboard.pages.hierarchy import build_agent_hierarchy
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            res = await c.admin_search_traces(limit=500)
            raw_traces: list[JsonDict] = as_json_dict_list(res.get("traces"))
            events = filter_traces_for_hierarchy(resolved, raw_traces)
            hierarchy_raw = build_agent_hierarchy(events)
            ctx["total_events"] = len(events)
            ctx["hierarchy"] = hierarchy_raw
            ctx["hierarchy_json"] = json.dumps(hierarchy_raw, ensure_ascii=False)
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("agent_hierarchy_context:brain", exc)
    return ctx


# ---------------------------------------------------------------------------
# traces_search_context
# ---------------------------------------------------------------------------


async def traces_search_context(
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
    time_range: str = DEFAULT_TRACE_TIME_RANGE,
    tenant_id: str = "",
    agent_id: str = "",
    graph_name: str = "",
    user_id: str = "",
    session_id: str = "",
    service: str = "",
) -> TracesSearchContext:
    """Traces search page context."""
    ctx: TracesSearchContext = {
        "active_nav": "traces",
        "traces": [],
        "total_traces": 0,
        "agent_ids": [],
        "agent_id": agent_id,
        "tenant_ids": [],
        "tenant_id": tenant_id,
        "graph_names": [],
        "graph_name": graph_name,
        "user_ids": [],
        "user_id": user_id,
        "session_id": session_id,
        "service": service,
        "time_range": time_range or DEFAULT_TRACE_TIME_RANGE,
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            hours = _hours_for_time_range(ctx["time_range"])
            res = await c.admin_search_traces(
                tenant_id=tenant_id or None,
                agent_id=agent_id or None,
                service=service or None,
                hours=hours,
                limit=200,
            )
            raw_traces: list[JsonDict] = as_json_dict_list(res.get("traces"))
            traces: list[JsonDict] = []
            for trace in raw_traces:
                if tenant_id and as_str(trace.get("tenant_id")) != tenant_id:
                    continue
                if graph_name and as_str(trace.get("graph_name")) != graph_name:
                    continue
                if user_id and as_str(trace.get("user_id")) != user_id:
                    continue
                if session_id and as_str(trace.get("session_id")) != session_id:
                    continue
                if _enrich_trace_for_display(trace, service=service):
                    traces.append(trace)
            ctx["traces"] = traces
            ctx["total_traces"] = len(traces)

            fo = await c.get_filter_options(tenant_id=tenant_id or None)
            ctx["agent_ids"] = _string_list(fo.get("agent_ids"))
            ctx["tenant_ids"] = _string_list(fo.get("tenant_ids"))
            ctx["graph_names"] = _string_list(fo.get("graph_names"))
            ctx["user_ids"] = _string_list(fo.get("user_ids"))
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        hint = _log_builder_fallback("traces_search_context:brain", exc)
        if hint:
            ctx["error_message"] = hint
    return ctx


# ---------------------------------------------------------------------------
# trace_detail_context
# ---------------------------------------------------------------------------


async def trace_detail_context(
    trace_id: str,
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> TraceDetailContext:
    """Trace detail page context."""
    ctx: TraceDetailContext = {
        "active_nav": "traces",
        "trace_id": trace_id,
        "trace": None,
        "cost_usd": 0.0,
        "session_traces": [],
        "journey_steps": [],
        "related_episodes": [],
        "related_cells": [],
        "redis_state": {},
        "langfuse_url": "",
        "graph_info_json": "{}",
        "messages_flow_json": "[]",
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            trace = await c.admin_get_trace_details(trace_id)

            related_episodes: list[JsonDict] = []
            related_cells: list[JsonDict] = []
            session_traces: list[JsonDict] = []

            if trace is not None:
                related_episodes = await c.get_related_episodes(trace_id)
                tenant_id = as_str(trace.get("tenant_id")) or None
                related_cells = await c.get_cells(limit=10, tenant_id=tenant_id)
                session_id = as_str(trace.get("session_id")) or None
                if session_id:
                    session_traces = await c.get_session_traces(session_id, tenant_id=tenant_id)
        finally:
            if owns:
                await c.close()

        from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context

        detail = build_trace_detail_context(
            trace,
            trace_id,
            related_episodes=related_episodes,
            related_cells=related_cells,
            session_traces=session_traces,
        )
        ctx = detail
    except Exception as exc:
        _log_builder_fallback("trace_detail:brain", exc)
    return ctx


# ---------------------------------------------------------------------------
# events_search_context
# ---------------------------------------------------------------------------


async def events_search_context(
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> EventsSearchContext:
    """Events search page context."""
    ctx: EventsSearchContext = {
        "active_nav": "events",
        "event_type": "",
        "agent_id": "",
        "trace_id": "",
        "session_id": "",
        "tenant_id": "",
        "search_query": "",
        "time_range": "24h",
        "agent_events": [],
        "memory_events": [],
        "total_events": 0,
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            res = await c.search_episodes(limit=100)
            raw_events: list[JsonDict] = as_json_dict_list(res.get("events"))

            agent_events: list[JsonDict] = []
            memory_events: list[JsonDict] = []

            for ep in raw_events:
                meta = as_json_dict(ep.get("metadata"))
                ep_type = _episode_event_type(ep)
                user_id = as_str(ep.get("user_id"))

                item: JsonDict = {
                    "id": ep.get("id"),
                    "event_type": ep_type,
                    "agent_id": user_id,
                    "created_at": ep.get("created_at"),
                    "content": ep.get("content"),
                    "trace_id": as_str(meta.get("trace_id")),
                    "session_id": ep.get("session_id"),
                }

                if ep_type in _AGENT_EVENT_TYPES:
                    agent_events.append(item)
                else:
                    memory_events.append(item)

            ctx["agent_events"] = agent_events
            ctx["memory_events"] = memory_events
            ctx["total_events"] = len(agent_events) + len(memory_events)
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("events_search_context:brain", exc)
    return ctx


# ---------------------------------------------------------------------------
# event_detail_context
# ---------------------------------------------------------------------------


async def event_detail_context(
    event_id: str,
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> EventDetailContext:
    """Event detail page context."""
    ctx: EventDetailContext = {
        "active_nav": "events",
        "event_id": event_id,
        "event": None,
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            res = await c.search_episodes(limit=500)
            raw_events: list[JsonDict] = as_json_dict_list(res.get("events"))

            for ep in raw_events:
                if ep.get("id") != event_id:
                    continue
                meta = as_json_dict(ep.get("metadata"))
                ctx["event"] = {
                    "id": ep.get("id"),
                    "event_type": _episode_event_type(ep),
                    "agent_id": as_str(ep.get("user_id")),
                    "trace_id": as_str(meta.get("trace_id")),
                    "session_id": ep.get("session_id"),
                    "created_at": ep.get("created_at"),
                    "content": ep.get("content"),
                    "metadata": meta,
                }
                break
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("event_detail_context:brain", exc)
    return ctx


# ---------------------------------------------------------------------------
# memory_stats_context
# ---------------------------------------------------------------------------


async def memory_stats_context(
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> MemoryStatsContext:
    """Memory stats page context."""
    ctx: MemoryStatsContext = {
        "active_nav": "memory",
        "tenant_id": "",
        "layer": "",
        "time_range": "24h",
        "layer_stats": {},
        "cells": [],
        "knowledge_stats": {"total": 0},
        "recent_events": [],
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            mem = await c.admin_get_memory_layer_stats()
            nodes = await c.get_cells(limit=50)
            eps = await c.search_episodes(limit=30)

            cells_stats = as_json_dict(mem.get("cells"))
            ctx["layer_stats"] = {
                "episodic": {
                    "total_items": as_int(as_json_dict(mem.get("episodic_events")).get("count"))
                },
                "knowledge": {
                    "total_items": as_int(cells_stats.get("count")),
                    "by_source_type": as_json_dict(cells_stats.get("by_source_type")),
                },
            }
            ctx["cells"] = nodes

            raw_events: list[JsonDict] = as_json_dict_list(eps.get("events"))
            recent_events: list[JsonDict] = []
            for ep in raw_events:
                recent_events.append(
                    {
                        "event_type": _episode_event_type(ep),
                        "user_id": as_str(ep.get("user_id")),
                        "created_at": ep.get("created_at"),
                        "content": ep.get("content"),
                        "tenant_id": ep.get("tenant_id"),
                    }
                )
            ctx["recent_events"] = recent_events
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("memory_stats_context:brain", exc)
    return ctx


# ---------------------------------------------------------------------------
# memory_events_context
# ---------------------------------------------------------------------------


async def memory_events_context(
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> MemoryEventsContext:
    """Memory events page context."""
    ctx: MemoryEventsContext = {
        "active_nav": "memory",
        "events": [],
        "tenant_id": "",
        "data_type": "",
        "subagent_id": "",
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            eps = await c.search_episodes(limit=100)
            raw_events: list[JsonDict] = as_json_dict_list(eps.get("events"))

            events: list[JsonDict] = []
            for ep in raw_events:
                events.append(
                    {
                        "data_type": _episode_event_type(ep),
                        "user_id": as_str(ep.get("user_id")),
                        "tenant_id": ep.get("tenant_id"),
                        "created_at": ep.get("created_at"),
                        "content": ep.get("content"),
                    }
                )
            ctx["events"] = events
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("memory_events_context:brain", exc)
    return ctx


# ---------------------------------------------------------------------------
# chart_data_payload
# ---------------------------------------------------------------------------


async def chart_data_payload(
    *,
    client: "BrainAdminClient | None" = None,  # noqa: F821
) -> ChartDataPayload:
    """Chart data API payload from analytics traces_per_hour."""
    payload: ChartDataPayload = {
        "labels": [],
        "completed": [],
        "failed": [],
        "running": [],
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        c: BrainAdminClient = client or BrainAdminClient()
        try:
            analytics = await c.get_analytics_summary()
            for item in as_json_dict_list(analytics.get("traces_per_hour")):
                payload["labels"].append(as_str(item.get("hour")))
                count = as_int(item.get("count"))
                payload["completed"].append(count)
                payload["failed"].append(0)
                payload["running"].append(0)
        finally:
            if owns:
                await c.close()
    except Exception as exc:
        _log_builder_fallback("chart_data_payload:brain", exc)
    return payload

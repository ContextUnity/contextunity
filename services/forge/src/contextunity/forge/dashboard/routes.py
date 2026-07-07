"""ContextForge dashboard HTTP routes — GridViewSpec + Starlette."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from contextunity.forge.dashboard.pages.builders import (
    agent_detail_context,
    agent_hierarchy_context,
    agents_list_context,
    chart_data_payload,
    event_detail_context,
    events_search_context,
    index_context,
    memory_events_context,
    memory_stats_context,
    trace_detail_context,
    traces_search_context,
)
from contextunity.forge.dashboard.pages.rows import agents_rows, traces_rows
from contextunity.forge.dashboard.pages.specs import (
    build_agent_detail_spec,
    build_agent_hierarchy_spec,
    build_agents_spec,
    build_event_detail_spec,
    build_events_spec,
    build_index_spec,
    build_memory_events_spec,
    build_memory_stats_spec,
    build_trace_detail_spec,
    build_traces_spec,
    filter_agent_rows,
)
from contextunity.forge.dashboard.prefs import save_grid_prefs
from contextunity.forge.dashboard.render import render_dashboard_page


async def dashboard_index(request: Request) -> JSONResponse | object:
    """Dashboard index page — GET /"""
    ctx = await index_context(tenant_id=request.query_params.get("tenant_id", ""))
    spec = build_index_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Dashboard",
        active_nav="index",
    )


async def agents_list(request: Request) -> JSONResponse | object:
    """Agents list page — GET /agents/"""
    ctx = await agents_list_context()
    tenant = request.query_params.get("tenant", "").strip()
    status = request.query_params.get("status", "").strip()
    ctx["tenant_filter"] = tenant
    ctx["status_filter"] = status
    all_rows = agents_rows(ctx["agents"])
    spec = build_agents_spec(ctx, rows=all_rows)
    visible = filter_agent_rows(all_rows, tenant=tenant, status=status)
    return await render_dashboard_page(
        request,
        spec,
        visible,
        page_title="Agents",
        active_nav="agents",
        page_layout="table",
    )


async def agent_detail(request: Request) -> JSONResponse | object:
    """Agent detail page — GET /agents/{pk:int}/"""
    pk = int(request.path_params["pk"])
    ctx = await agent_detail_context(pk)
    spec = build_agent_detail_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Agent Detail",
        active_nav="agents",
    )


async def agent_hierarchy(request: Request) -> JSONResponse | object:
    """Agent hierarchy visualization — GET /agents/hierarchy/[{trace_id}/]"""
    trace_id = request.path_params.get("trace_id")
    ctx = await agent_hierarchy_context(trace_id)
    spec = build_agent_hierarchy_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Agent Hierarchy",
        active_nav="agents",
    )


async def events_search(request: Request) -> JSONResponse | object:
    """Events search page — GET /events/"""
    ctx = await events_search_context()
    spec = build_events_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Events",
        active_nav="events",
        page_layout="table",
    )


async def event_detail(request: Request) -> JSONResponse | object:
    """Event detail page — GET /events/{event_id}/"""
    event_id = request.path_params["event_id"]
    ctx = await event_detail_context(event_id)
    spec = build_event_detail_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Event Detail",
        active_nav="events",
    )


async def memory_stats(request: Request) -> JSONResponse | object:
    """Memory stats page — GET /memory/"""
    ctx = await memory_stats_context()
    spec = build_memory_stats_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Memory",
        active_nav="memory",
        page_layout="table",
    )


async def memory_events(request: Request) -> JSONResponse | object:
    """Memory events page — GET /memory/events/"""
    ctx = await memory_events_context()
    spec = build_memory_events_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Memory Events",
        active_nav="memory",
        page_layout="table",
    )


async def traces_search(request: Request) -> JSONResponse | object:
    """Traces search page — GET /traces/"""
    from contextunity.forge.dashboard.pages.builders import DEFAULT_TRACE_TIME_RANGE

    qp = request.query_params
    ctx = await traces_search_context(
        time_range=qp.get("range") or DEFAULT_TRACE_TIME_RANGE,
        tenant_id=qp.get("tenant_id", ""),
        agent_id=qp.get("agent_id", ""),
        graph_name=qp.get("graph_name", ""),
        user_id=qp.get("user_id", ""),
        session_id=qp.get("session_id", ""),
        service=qp.get("service", ""),
    )
    spec = build_traces_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        traces_rows(ctx["traces"]),
        page_title="Traces",
        active_nav="traces",
        page_layout="table",
    )


async def trace_detail(request: Request) -> JSONResponse | object:
    """Trace detail page — GET /traces/{trace_id}/"""
    trace_id = request.path_params["trace_id"]
    ctx = await trace_detail_context(trace_id)
    spec = build_trace_detail_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Trace Detail",
        active_nav="traces",
    )


async def chart_data(request: Request) -> JSONResponse:
    """/api/chart-data/ — JSON payload for frontend charts."""
    return JSONResponse(await chart_data_payload())


routes: list[Route] = [
    Route("/grid/preferences/", save_grid_prefs, methods=["POST"], name="api_grid_preferences"),
    Route("/", dashboard_index, name="dashboard_index"),
    Route("/agents/", agents_list, name="agents_list"),
    Route("/agents/{pk:int}/", agent_detail, name="agent_detail"),
    Route("/agents/hierarchy/", agent_hierarchy, name="agent_hierarchy"),
    Route("/agents/hierarchy/{trace_id}/", agent_hierarchy, name="agent_hierarchy_by_trace"),
    Route("/events/", events_search, name="events_search"),
    Route("/events/{event_id}/", event_detail, name="event_detail"),
    Route("/memory/", memory_stats, name="memory_stats"),
    Route("/memory/events/", memory_events, name="memory_events"),
    Route("/traces/", traces_search, name="traces_search"),
    Route("/traces/{trace_id}", trace_detail, name="trace_detail_noslash"),
    Route("/traces/{trace_id}/", trace_detail, name="trace_detail"),
    Route("/api/chart-data/", chart_data, name="chart_data"),
]

__all__ = ["routes"]

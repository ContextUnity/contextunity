"""ContextForge dashboard HTTP routes — GridViewSpec + Starlette."""

from __future__ import annotations

from urllib.parse import urlencode
from uuid import UUID

from contextunity.core.permissions import Permissions
from contextunity.core.udb import DebugCaseState
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from contextunity.forge.auth.middleware import get_token_from_request
from contextunity.forge.dashboard.context_types import TracesSearchContext
from contextunity.forge.dashboard.pages.builders import (
    agent_detail_context,
    agent_hierarchy_context,
    agents_list_context,
    chart_data_payload,
    index_context,
    memory_stats_context,
    trace_detail_context,
    traces_search_context,
)
from contextunity.forge.dashboard.pages.debug_cases import (
    build_debug_case_detail_spec,
    build_debug_cases_spec,
    debug_case_detail_context,
    debug_case_rows,
    debug_cases_context,
)
from contextunity.forge.dashboard.pages.rows import agents_rows, traces_rows
from contextunity.forge.dashboard.pages.specs import (
    build_agent_detail_spec,
    build_agent_hierarchy_spec,
    build_agents_spec,
    build_index_spec,
    build_memory_stats_spec,
    build_trace_detail_spec,
    build_traces_spec,
    filter_agent_rows,
)
from contextunity.forge.dashboard.prefs import save_grid_prefs
from contextunity.forge.dashboard.render import render_dashboard_page


def _dashboard_tenant_id(request: Request) -> str:
    """Resolve a tenant that a restricted dashboard token may read."""
    requested = request.query_params.get("tenant_id", "").strip()
    token = get_token_from_request(request)
    if token is None or token.has_permission(Permissions.ADMIN_ALL):
        return requested
    if requested:
        if token.can_access_tenant(requested):
            return requested
        raise HTTPException(403, detail="tenant access denied")
    allowed = tuple(tenant for tenant in token.allowed_tenants if tenant)
    if len(allowed) == 1:
        return allowed[0]
    raise HTTPException(400, detail="tenant_id is required for this token")


async def dashboard_index(request: Request) -> JSONResponse | object:
    """Dashboard index page — GET /"""
    ctx = await index_context(tenant_id=_dashboard_tenant_id(request))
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
    resolved_tenant = _dashboard_tenant_id(request)
    ctx = await agents_list_context(tenant_id=resolved_tenant)
    tenant = resolved_tenant or request.query_params.get("tenant", "").strip()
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
    """Agent detail page — GET /agents/{agent_id}/."""
    agent_id = str(request.path_params["agent_id"])
    ctx = await agent_detail_context(agent_id, tenant_id=_dashboard_tenant_id(request))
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
    trace_id = (
        request.path_params.get("trace_id") or request.query_params.get("trace_id") or ""
    ).strip()
    tenant_id = _dashboard_tenant_id(request)
    ctx = await agent_hierarchy_context(trace_id, tenant_id=tenant_id)
    spec = build_agent_hierarchy_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Agent Hierarchy",
        active_nav="agents",
    )


async def memory_stats(request: Request) -> JSONResponse | object:
    """Memory stats page — GET /memory/"""
    ctx = await memory_stats_context(tenant_id=_dashboard_tenant_id(request))
    spec = build_memory_stats_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Memory",
        active_nav="memory",
        page_layout="table",
    )


async def traces_search(request: Request) -> JSONResponse | object:
    """Traces search page — GET /traces/"""
    from contextunity.forge.dashboard.pages.builders import (
        DEFAULT_TRACE_TIME_RANGE,
        TRACE_PAGE_SIZE,
    )

    qp = request.query_params
    service = qp.get("service", "").strip()
    if service:
        raise HTTPException(400, detail="service filter is unsupported by canonical Trace storage")
    for field_name in ("graph_name", "user_id", "session_id"):
        value = qp.get(field_name)
        if value is not None and value.isspace():
            raise HTTPException(400, detail=f"{field_name} must not be whitespace-only")
    page = _bounded_query_int(request, "page", default=1, minimum=1, maximum=None)
    ctx = await traces_search_context(
        time_range=qp.get("range") or DEFAULT_TRACE_TIME_RANGE,
        tenant_id=_dashboard_tenant_id(request),
        agent_id=qp.get("agent_id", ""),
        graph_name=qp.get("graph_name", ""),
        user_id=qp.get("user_id", ""),
        session_id=qp.get("session_id", ""),
        service="",
        page=page,
    )
    if page > 1:
        ctx["previous_page_url"] = _traces_page_url(request, ctx, page=page - 1)
    if page * TRACE_PAGE_SIZE < ctx["total_traces"]:
        ctx["next_page_url"] = _traces_page_url(request, ctx, page=page + 1)
    spec = build_traces_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        traces_rows(ctx["traces"]),
        page_title="Traces",
        active_nav="traces",
        page_layout="table",
    )


def _traces_page_url(request: Request, ctx: TracesSearchContext, *, page: int) -> str:
    """Build one canonical trace page URL from resolved, tenant-safe filters."""
    query: list[tuple[str, str]] = []
    for name, value in (
        ("tenant_id", ctx["tenant_id"]),
        ("agent_id", ctx["agent_id"]),
        ("graph_name", ctx["graph_name"]),
        ("user_id", ctx["user_id"]),
        ("session_id", ctx["session_id"]),
        ("range", ctx["time_range"]),
    ):
        if value:
            query.append((name, value))
    query.append(("page", str(page)))
    return f"{request.url_for('traces_search')}?{urlencode(query)}"


async def trace_detail(request: Request) -> JSONResponse | object:
    """Trace detail page — GET /traces/{trace_id}/"""
    trace_id = request.path_params["trace_id"]
    ctx = await trace_detail_context(trace_id, tenant_id=_dashboard_tenant_id(request))
    spec = build_trace_detail_spec(ctx)
    return await render_dashboard_page(
        request,
        spec,
        (),
        page_title="Trace Detail",
        active_nav="traces",
    )


def _bounded_query_int(
    request: Request,
    name: str,
    *,
    default: int,
    minimum: int,
    maximum: int | None,
) -> int:
    raw = request.query_params.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise HTTPException(400, detail=f"{name} must be an integer") from exc
    if maximum is not None and (value < minimum or value > maximum):
        raise HTTPException(400, detail=f"{name} must be between {minimum} and {maximum}")
    if value < minimum:
        raise HTTPException(400, detail=f"{name} must be at least {minimum}")
    return value


def _strict_query_bool(raw: str | None, *, name: str) -> bool:
    """Parse one documented boolean query value without widening malformed input."""
    if raw is None:
        return False
    value = raw.strip().lower()
    if value in {"0", "false", "no"}:
        return False
    if value in {"1", "true", "yes"}:
        return True
    raise HTTPException(400, detail=f"{name} must be true or false")


def _strict_query_uuid(raw: str | None, *, name: str) -> str | None:
    """Normalize one optional UUID query value or reject it at the HTTP boundary."""
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        raise HTTPException(400, detail=f"{name} must be a UUID")
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(400, detail=f"{name} must be a UUID") from exc


async def debug_cases(request: Request) -> JSONResponse | object:
    """Distinct bounded UDB list — GET /debug-cases/."""
    qp = request.query_params
    tenant_id = _dashboard_tenant_id(request)
    if not tenant_id:
        raise HTTPException(400, detail="tenant_id is required")
    state_raw = qp.get("state", "").strip()
    state: DebugCaseState | None = None
    if state_raw == "open":
        state = "open"
    elif state_raw == "resolved":
        state = "resolved"
    elif state_raw:
        raise HTTPException(400, detail="state must be open or resolved")
    ctx = await debug_cases_context(
        tenant_id=tenant_id,
        state=state,
        minimum_fault_count=_bounded_query_int(
            request, "minimum_fault_count", default=1, minimum=1, maximum=1_000_000
        ),
        trace_id=_strict_query_uuid(qp.get("trace_id"), name="trace_id"),
        graph_run_id=_strict_query_uuid(qp.get("graph_run_id"), name="graph_run_id"),
        recurring=_strict_query_bool(qp.get("recurring"), name="recurring"),
        limit=_bounded_query_int(request, "limit", default=20, minimum=1, maximum=100),
    )
    return await render_dashboard_page(
        request,
        build_debug_cases_spec(ctx),
        debug_case_rows(ctx["cases"]),
        page_title="Debug Cases",
        active_nav="debug-cases",
        page_layout="table",
    )


async def debug_case_detail(request: Request) -> JSONResponse | object:
    """Bounded UDB detail — GET /debug-cases/{case_id}/."""
    tenant_id = _dashboard_tenant_id(request)
    if not tenant_id:
        raise HTTPException(400, detail="tenant_id is required")
    ctx = await debug_case_detail_context(
        tenant_id=tenant_id,
        case_id=str(request.path_params["case_id"]),
        history_limit=_bounded_query_int(
            request, "history_limit", default=20, minimum=1, maximum=100
        ),
    )
    return await render_dashboard_page(
        request,
        build_debug_case_detail_spec(ctx),
        (),
        page_title="DebugCase Detail",
        active_nav="debug-cases",
    )


async def chart_data(request: Request) -> JSONResponse:
    """/api/chart-data/ — JSON payload for frontend charts."""
    return JSONResponse(await chart_data_payload(tenant_id=_dashboard_tenant_id(request)))


routes: list[Route] = [
    Route("/grid/preferences/", save_grid_prefs, methods=["POST"], name="api_grid_preferences"),
    Route("/", dashboard_index, name="dashboard_index"),
    Route("/agents/", agents_list, name="agents_list"),
    Route("/agents/hierarchy/", agent_hierarchy, name="agent_hierarchy"),
    Route("/agents/hierarchy/{trace_id}/", agent_hierarchy, name="agent_hierarchy_by_trace"),
    Route("/agents/{agent_id}/", agent_detail, name="agent_detail"),
    Route("/memory/", memory_stats, name="memory_stats"),
    Route("/traces/", traces_search, name="traces_search"),
    Route("/traces/{trace_id}", trace_detail, name="trace_detail_noslash"),
    Route("/traces/{trace_id}/", trace_detail, name="trace_detail"),
    Route("/debug-cases/", debug_cases, name="debug_cases"),
    Route("/debug-cases/{case_id}/", debug_case_detail, name="debug_case_detail"),
    Route("/api/chart-data/", chart_data, name="chart_data"),
]

__all__ = ["routes"]

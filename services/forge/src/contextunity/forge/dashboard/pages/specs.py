"""GridViewSpec builders for ContextForge dashboard pages (WS-4)."""

from __future__ import annotations

import json
from collections.abc import Sequence

from contextunity.core.narrowing import as_int, as_json_dict, as_str
from contextunity.core.types import is_json_dict, is_object_list
from grid_view_spec.search.facets import apply_faceted_options, compute_row_facets
from grid_view_spec.types.actions import GridViewLinkAction
from grid_view_spec.types.blocks import GridViewBlock
from grid_view_spec.types.content import (
    GridViewCard,
    GridViewCards,
    GridViewChart,
    GridViewCharts,
    GridViewContent,
    GridViewTemplate,
)
from grid_view_spec.types.filters_v2 import (
    GridViewFilter,
    GridViewFilterOption,
    GridViewFilters,
    GridViewFilterState,
)
from grid_view_spec.types.header import GridViewHeader
from grid_view_spec.types.json import JsonObject
from grid_view_spec.types.layout import GridViewArea, GridViewLayout
from grid_view_spec.types.spec import GridViewSpec
from grid_view_spec.types.table_v2 import GridViewColumn, GridViewTable
from grid_view_spec.types.toolbar import GridViewCounter, GridViewSearch, GridViewToolbar

from contextunity.forge.dashboard.context_types import (
    AgentDetailContext,
    AgentHierarchyContext,
    AgentsListContext,
    EventDetailContext,
    EventsSearchContext,
    IndexContext,
    MemoryEventsContext,
    MemoryStatsContext,
    TraceDetailContext,
    TracesSearchContext,
)
from contextunity.forge.dashboard.json_convert import json_object_row, to_json_object, to_json_value
from contextunity.forge.dashboard.pages.rows import (
    cell_rows,
    events_rows,
    memory_events_rows,
    tool_usage_rows,
)


def _fmt_num(value: object) -> str:
    return f"{as_int(value):,}"


def _header(block_id: str, title: str, *, subtitle: str = "") -> GridViewHeader:
    return GridViewHeader(id=block_id, title=title, subtitle=subtitle, presentation="plain")


def _select_filter(
    filter_id: str,
    label: str,
    param: str,
    options: list[str],
    *,
    current: str = "",
) -> GridViewFilter:
    return GridViewFilter(
        id=filter_id,
        label=label,
        param=param,
        type="select",
        scope="server",
        options=tuple(GridViewFilterOption(value=v, label=v) for v in options),
        default=current or None,
    )


def _text_filter(filter_id: str, label: str, param: str, *, current: str = "") -> GridViewFilter:
    return GridViewFilter(
        id=filter_id,
        label=label,
        param=param,
        type="text",
        scope="server",
        default=current or None,
    )


def _table_card_layout(
    *,
    header_id: str,
    toolbar_id: str,
    table_id: str,
    filters_id: str | None = None,
    extra_blocks: tuple[str, ...] = (),
) -> GridViewLayout:
    root_blocks: list[str] = [header_id, *extra_blocks]
    card_blocks: list[str] = [toolbar_id, table_id]
    if filters_id:
        card_blocks.insert(0, filters_id)
    return GridViewLayout(
        root=GridViewArea(
            id="root",
            type="stack",
            blocks=tuple(root_blocks),
            areas=(
                GridViewArea(
                    id=f"{table_id}_card",
                    type="table-card",
                    blocks=tuple(card_blocks),
                ),
            ),
        ),
    )


def _simple_table(
    table_id: str,
    columns: tuple[GridViewColumn, ...],
    *,
    row_href: str = "",
    empty_message: str = "No rows found.",
) -> GridViewTable:
    row_action = None
    if row_href:
        row_action = GridViewLinkAction(id=f"{table_id}_row", label="", href=row_href)
    return GridViewTable(
        id=table_id,
        backend="simple",
        columns=columns,
        row_action=row_action,
        empty_message=empty_message,
        striped=True,
    )


def build_index_spec(ctx: IndexContext) -> GridViewSpec:
    header_id = "index_header"
    cards_id = "index_kpis"
    charts_id = "index_charts"
    tools_id = "index_tools"

    cards = (
        GridViewCard(
            id="agents",
            title="Agents",
            value=str(ctx.get("total_agents", 0)),
            subtitle=f"{ctx.get('active_agents', 0)} active",
            icon="🤖",
            href="/agents/",
        ),
        GridViewCard(
            id="traces",
            title="Traces",
            value=str(ctx.get("total_traces", 0)),
            subtitle=f"{ctx.get('traces_24h', 0)} last 24h",
            icon="📊",
            href="/traces/",
        ),
        GridViewCard(
            id="episodes",
            title="Episodes",
            value=str(ctx.get("total_episodes", 0)),
            icon="⚡",
            href="/events/",
        ),
        GridViewCard(
            id="knowledge",
            title="Knowledge",
            value=str(ctx.get("total_cells", 0)),
            icon="🧠",
            href="/memory/",
        ),
        GridViewCard(
            id="tokens",
            title="Tokens (24h)",
            value=_fmt_num(ctx.get("tokens_24h_total", 0)),
            subtitle=f"{_fmt_num(ctx.get('total_tokens', 0))} total",
            icon="🔤",
        ),
        GridViewCard(
            id="latency",
            title="Avg Latency",
            value=f"{ctx.get('avg_timing_ms', 0)}ms",
            subtitle=f"P95: {ctx.get('p95_timing_ms', 0)}ms",
            icon="⏱",
        ),
        GridViewCard(
            id="cost",
            title="Cost (Total)",
            value=f"${ctx.get('total_cost', '0.0000')}",
            subtitle=f"${ctx.get('cost_24h_total', '0.0000')} last 24h",
            icon="💸",
        ),
        GridViewCard(
            id="sessions",
            title="Sessions",
            value=str(ctx.get("unique_sessions", 0)),
            subtitle=f"{ctx.get('unique_users', 0)} users",
            icon="👥",
        ),
    )

    blocks: list[GridViewBlock] = [
        _header(
            header_id,
            "ContextForge Dashboard",
            subtitle="Real-time observability for your AI agent ecosystem",
        ),
        GridViewCards(id=cards_id, cards=cards, presentation="grid"),
    ]

    traces_per_hour_raw = ctx["traces_per_hour_json"]
    hourly: list[object] = []
    try:
        parsed_hours: object = json.loads(traces_per_hour_raw)
    except json.JSONDecodeError:
        parsed_hours = []
    if is_object_list(parsed_hours):
        hourly = parsed_hours

    chart_data: tuple[JsonObject, ...] = ()
    if hourly:
        chart_data = tuple(
            json_object_row(
                hour=as_str(item.get("hour")),
                count=as_int(item.get("count")),
            )
            for item in hourly
            if is_json_dict(item)
        )
        if chart_data:
            blocks.append(
                GridViewCharts(
                    id=charts_id,
                    charts=(
                        GridViewChart(
                            id="traces_24h",
                            type="bar",
                            title="Trace Activity (24h)",
                            x="hour",
                            y=("count",),
                            data=chart_data,
                        ),
                    ),
                    presentation="single",
                )
            )

    has_charts = bool(chart_data)
    has_tools = False

    tool_usage = ctx.get("tool_usage") or {}
    if tool_usage:
        has_tools = True
        blocks.append(
            GridViewTable(
                id=tools_id,
                backend="simple",
                columns=(
                    GridViewColumn(id="tool", label="Tool", field="tool"),
                    GridViewColumn(
                        id="count",
                        label="Count",
                        field="count",
                        type="number",
                        align="right",
                    ),
                ),
                rows=tuple(tool_usage_rows(tool_usage)),
                empty_message="No tool usage data.",
                striped=True,
            )
        )

    root_blocks = [header_id, cards_id]
    extra_areas: list[GridViewArea] = []
    if has_charts:
        root_blocks.append(charts_id)
    if has_tools:
        extra_areas.append(GridViewArea(id="tools_card", type="table-card", blocks=(tools_id,)))

    return GridViewSpec(
        id="forge_index",
        blocks=tuple(blocks),
        layout=GridViewLayout(
            root=GridViewArea(
                id="root",
                type="stack",
                blocks=tuple(root_blocks),
                areas=tuple(extra_areas),
            ),
        ),
    )


# Agent facet param → row field. "tenant" filter maps to the row's "tenant_id".
_AGENT_FACET_FIELD = {"tenant": "tenant_id", "status": "status"}


def filter_agent_rows(
    rows: Sequence[JsonObject],
    *,
    tenant: str = "",
    status: str = "",
    exclude: str | None = None,
) -> list[JsonObject]:
    """Filter agent rows by tenant/status, omitting ``exclude`` (exclude-own faceting)."""
    out = list(rows)
    if tenant and exclude != "tenant":
        out = [r for r in out if as_str(r.get("tenant_id")) == tenant]
    if status and exclude != "status":
        out = [r for r in out if as_str(r.get("status")) == status]
    return out


def build_agents_spec(ctx: AgentsListContext, *, rows: Sequence[JsonObject] = ()) -> GridViewSpec:
    header_id = "agents_header"
    filters_id = "agents_filters"
    toolbar_id = "agents_toolbar"
    table_id = "agents_table"

    tenant_current = as_str(ctx.get("tenant_filter"))
    status_current = as_str(ctx.get("status_filter"))
    tenants = [as_str(t) for t in ctx["tenants"] if as_str(t)]
    schema = (
        _select_filter("tenant", "Tenant", "tenant", tenants, current=tenant_current),
        _select_filter(
            "status", "Status", "status", ["active", "inactive", "error"], current=status_current
        ),
    )
    if rows:
        facets = compute_row_facets(
            schema,
            apply_filters=lambda exclude: filter_agent_rows(
                rows, tenant=tenant_current, status=status_current, exclude=exclude
            ),
            field_for=lambda f: _AGENT_FACET_FIELD.get(f.param, f.param),
        )
        schema = apply_faceted_options(schema, facets)
    filters = GridViewFilters(
        id=filters_id,
        presentation="panel",
        schema=schema,
        state=GridViewFilterState(values={"tenant": tenant_current, "status": status_current}),
        target=table_id,
        auto_apply=False,
        facets=True,
    )
    toolbar = GridViewToolbar(
        id=toolbar_id,
        target=table_id,
        filters=filters_id,
        counters=(
            GridViewCounter(
                id="agents_count",
                label="Agents",
                value=len(ctx["agents"]),
            ),
        ),
    )
    table = _simple_table(
        table_id,
        (
            GridViewColumn(id="name", label="Agent", field="agent_name"),
            GridViewColumn(id="tenant", label="Tenant", field="tenant_id"),
            GridViewColumn(id="status", label="Status", field="status"),
            GridViewColumn(
                id="requests",
                label="Requests",
                field="request_count",
                type="number",
                align="right",
            ),
            GridViewColumn(
                id="errors",
                label="Errors",
                field="error_count",
                type="number",
                align="right",
            ),
            GridViewColumn(
                id="success",
                label="Success %",
                field="success_pct",
                type="number",
                align="right",
            ),
        ),
        row_href="/agents/{id}/",
        empty_message="No agents registered.",
    )
    return GridViewSpec(
        id="forge_agents",
        blocks=(
            _header(header_id, "Agents", subtitle="Registered agents and runtime health"),
            filters,
            toolbar,
            table,
        ),
        layout=_table_card_layout(
            header_id=header_id,
            toolbar_id=toolbar_id,
            table_id=table_id,
        ),
    )


def build_agent_detail_spec(ctx: AgentDetailContext) -> GridViewSpec:
    header_id = "agent_detail_header"
    stats_id = "agent_detail_stats"
    table_id = "agent_executions"
    agent = ctx["agent"]
    agent_name = "—"
    if agent is not None:
        agent_name = agent.agent_name or agent.agent_id

    stats = ctx.get("stats", {})
    cards = (
        GridViewCard(id="total", title="Executions", value=str(as_int(stats.get("total")))),
        GridViewCard(id="completed", title="Completed", value=str(as_int(stats.get("completed")))),
        GridViewCard(id="failed", title="Failed", value=str(as_int(stats.get("failed")))),
        GridViewCard(
            id="tokens",
            title="Tokens",
            value=str(as_int(stats.get("total_tokens"))),
        ),
    )
    execution_rows: tuple[JsonObject, ...] = tuple(
        to_json_object(row) for row in ctx.get("executions", [])
    )
    table = GridViewTable(
        id=table_id,
        backend="simple",
        columns=(
            GridViewColumn(id="id", label="Execution", field="id"),
            GridViewColumn(id="status", label="Status", field="status"),
            GridViewColumn(id="created_at", label="Time", field="created_at", type="datetime"),
        ),
        rows=execution_rows,
        empty_message="No executions yet.",
        striped=True,
    )
    return GridViewSpec(
        id="forge_agent_detail",
        blocks=(
            _header(header_id, agent_name, subtitle=f"Agent #{ctx['agent_id']}"),
            GridViewCards(id=stats_id, cards=cards, presentation="panel"),
            table,
        ),
        layout=GridViewLayout(
            root=GridViewArea(
                id="root",
                type="stack",
                blocks=(header_id, stats_id, table_id),
            ),
        ),
    )


def build_traces_spec(ctx: TracesSearchContext) -> GridViewSpec:
    header_id = "traces_header"
    filters_id = "traces_filters"
    toolbar_id = "traces_toolbar"
    table_id = "traces_table"

    agent_opts = [as_str(v) for v in ctx.get("agent_ids", []) if as_str(v)]
    tenant_opts = [as_str(v) for v in ctx.get("tenant_ids", []) if as_str(v)]
    graph_opts = [as_str(v) for v in ctx.get("graph_names", []) if as_str(v)]
    user_opts = [as_str(v) for v in ctx.get("user_ids", []) if as_str(v)]

    filters = GridViewFilters(
        id=filters_id,
        presentation="panel",
        schema=(
            _select_filter(
                "agent_id",
                "Agent",
                "agent_id",
                agent_opts,
                current=as_str(ctx.get("agent_id")),
            ),
            _select_filter(
                "tenant_id",
                "Tenant",
                "tenant_id",
                tenant_opts,
                current=as_str(ctx.get("tenant_id")),
            ),
            _select_filter(
                "graph_name",
                "Graph",
                "graph_name",
                graph_opts,
                current=as_str(ctx.get("graph_name")),
            ),
            _select_filter(
                "user_id",
                "User",
                "user_id",
                user_opts,
                current=as_str(ctx.get("user_id")),
            ),
            _text_filter(
                "session_id",
                "Session",
                "session_id",
                current=as_str(ctx.get("session_id")),
            ),
            _select_filter(
                "range",
                "Time Range",
                "range",
                ["1h", "6h", "24h", "7d", "30d", "all"],
                current=as_str(ctx.get("time_range"), default="30d"),
            ),
        ),
        state=GridViewFilterState(
            values={
                "agent_id": as_str(ctx.get("agent_id")),
                "tenant_id": as_str(ctx.get("tenant_id")),
                "graph_name": as_str(ctx.get("graph_name")),
                "user_id": as_str(ctx.get("user_id")),
                "session_id": as_str(ctx.get("session_id")),
                "range": as_str(ctx.get("time_range"), default="30d"),
            }
        ),
        target=table_id,
        auto_apply=False,
        facets=True,
    )
    toolbar = GridViewToolbar(
        id=toolbar_id,
        target=table_id,
        filters=filters_id,
        search=GridViewSearch(param="q", backend="client", bind=table_id, compact=True),
        counters=(
            GridViewCounter(
                id="traces_count",
                label="Results",
                value=ctx["total_traces"],
            ),
        ),
    )
    table = _simple_table(
        table_id,
        (
            GridViewColumn(id="short_id", label="Trace", field="short_id"),
            GridViewColumn(id="tenant_id", label="Tenant", field="tenant_id"),
            GridViewColumn(id="agent_display", label="Agent", field="agent_display"),
            GridViewColumn(id="graph_display", label="Graph", field="graph_display"),
            GridViewColumn(id="platform", label="Env", field="platform"),
            GridViewColumn(
                id="tool_count",
                label="Tools",
                field="tool_count",
                type="number",
                align="right",
            ),
            GridViewColumn(
                id="tokens_display",
                label="Tokens",
                field="tokens_display",
                align="right",
            ),
            GridViewColumn(id="cost_usd", label="Cost", field="cost_usd", align="right"),
            GridViewColumn(
                id="duration_display",
                label="Duration",
                field="duration_display",
                align="right",
            ),
            GridViewColumn(id="created_at", label="Time", field="created_at", type="datetime"),
        ),
        row_href="/traces/{id}/",
        empty_message="No traces found. Try a wider time range.",
    )
    return GridViewSpec(
        id="forge_traces",
        blocks=(
            _header(
                header_id,
                "Execution Traces",
                subtitle=(
                    f"Agent execution traces from Context Brain · {ctx['total_traces']} results"
                ),
            ),
            filters,
            toolbar,
            table,
        ),
        layout=_table_card_layout(
            header_id=header_id,
            toolbar_id=toolbar_id,
            table_id=table_id,
        ),
    )


def build_events_spec(ctx: EventsSearchContext) -> GridViewSpec:
    header_id = "events_header"
    toolbar_id = "events_toolbar"
    table_id = "events_table"
    toolbar = GridViewToolbar(
        id=toolbar_id,
        target=table_id,
        search=GridViewSearch(param="q", backend="client", bind=table_id, compact=True),
        counters=(
            GridViewCounter(
                id="events_count",
                label="Events",
                value=ctx["total_events"],
            ),
        ),
    )
    combined = events_rows(ctx["agent_events"] + ctx["memory_events"])
    table = GridViewTable(
        id=table_id,
        backend="simple",
        columns=(
            GridViewColumn(id="event_type", label="Type", field="event_type"),
            GridViewColumn(id="agent_id", label="Agent", field="agent_id"),
            GridViewColumn(id="trace_id", label="Trace", field="trace_id"),
            GridViewColumn(id="session_id", label="Session", field="session_id"),
            GridViewColumn(id="created_at", label="Time", field="created_at", type="datetime"),
            GridViewColumn(id="content", label="Content", field="content"),
        ),
        rows=tuple(combined),
        row_action=GridViewLinkAction(id=f"{table_id}_row", label="", href="/events/{id}"),
        empty_message="No events found.",
        striped=True,
    )
    ctx_rows_note = GridViewContent(
        id="events_note",
        role="info",
        body=f"Showing {len(combined)} episodic events (agent + memory).",
    )
    return GridViewSpec(
        id="forge_events",
        blocks=(
            _header(header_id, "Events", subtitle="Episodic agent and memory events"),
            ctx_rows_note,
            toolbar,
            table,
        ),
        layout=GridViewLayout(
            root=GridViewArea(
                id="root",
                type="stack",
                blocks=(header_id, "events_note"),
                areas=(
                    GridViewArea(
                        id="events_card",
                        type="table-card",
                        blocks=(toolbar_id, table_id),
                    ),
                ),
            ),
        ),
    )


def build_event_detail_spec(ctx: EventDetailContext) -> GridViewSpec:
    header_id = "event_detail_header"
    body_id = "event_detail_body"
    event = ctx["event"]
    if event is None:
        body = GridViewContent(
            id=body_id,
            role="empty",
            body="Event not found.",
        )
        title = f"Event {ctx['event_id']}"
    else:
        lines = [
            f"Type: {as_str(event.get('event_type'))}",
            f"Agent: {as_str(event.get('agent_id'))}",
            f"Trace: {as_str(event.get('trace_id'))}",
            f"Session: {as_str(event.get('session_id'))}",
            f"Created: {as_str(event.get('created_at'))}",
            "",
            as_str(event.get("content")),
        ]
        body = GridViewContent(id=body_id, role="text", body="\n".join(lines))
        title = as_str(event.get("event_type"), default="Event")
    return GridViewSpec(
        id="forge_event_detail",
        blocks=(_header(header_id, title, subtitle=as_str(ctx["event_id"])), body),
        layout=GridViewLayout(
            root=GridViewArea(id="root", type="stack", blocks=(header_id, body_id)),
        ),
    )


def build_memory_stats_spec(ctx: MemoryStatsContext) -> GridViewSpec:
    header_id = "memory_header"
    cards_id = "memory_kpis"
    nodes_id = "memory_nodes"
    source_types_id = "memory_source_types"
    events_id = "memory_recent"

    layer_stats = ctx["layer_stats"]
    episodic = layer_stats.get("episodic")
    knowledge = layer_stats.get("knowledge")
    episodic_total = 0
    knowledge_total = 0
    if is_json_dict(episodic):
        episodic_total = as_int(episodic.get("total_items"))
    if is_json_dict(knowledge):
        knowledge_total = as_int(knowledge.get("total_items"))
    source_types = as_json_dict(knowledge.get("by_source_type")) if is_json_dict(knowledge) else {}
    cards = (
        GridViewCard(
            id="episodic",
            title="Episodic",
            value=str(episodic_total),
            icon="⚡",
        ),
        GridViewCard(
            id="knowledge",
            title="BrainCells",
            value=str(knowledge_total),
            icon="🧠",
        ),
    )
    nodes_table = GridViewTable(
        id=nodes_id,
        backend="simple",
        columns=(
            GridViewColumn(id="kind", label="Kind", field="kind"),
            GridViewColumn(id="label", label="Label", field="label"),
            GridViewColumn(id="tenant_id", label="Tenant", field="tenant_id"),
        ),
        rows=tuple(cell_rows(ctx["cells"])),
        empty_message="No BrainCells.",
        striped=True,
    )
    source_rows = tuple(
        json_object_row(source_type=to_json_value(source_type), count=to_json_value(count))
        for source_type, count in sorted(source_types.items())
    )
    source_table = GridViewTable(
        id=source_types_id,
        backend="simple",
        columns=(
            GridViewColumn(id="source_type", label="Source type", field="source_type"),
            GridViewColumn(id="count", label="Count", field="count"),
        ),
        rows=source_rows,
        empty_message="No BrainCell source types.",
        striped=True,
    )
    recent_rows: list[JsonObject] = []
    for ev in ctx["recent_events"]:
        recent_rows.append(
            json_object_row(
                event_type=to_json_value(ev.get("event_type")),
                user_id=to_json_value(ev.get("user_id")),
                created_at=to_json_value(ev.get("created_at")),
                content=as_str(ev.get("content"))[:120],
            )
        )
    events_table = GridViewTable(
        id=events_id,
        backend="simple",
        columns=(
            GridViewColumn(id="event_type", label="Type", field="event_type"),
            GridViewColumn(id="user_id", label="User", field="user_id"),
            GridViewColumn(id="created_at", label="Time", field="created_at", type="datetime"),
            GridViewColumn(id="content", label="Content", field="content"),
        ),
        rows=tuple(recent_rows),
        empty_message="No recent events.",
        striped=True,
    )
    return GridViewSpec(
        id="forge_memory",
        blocks=(
            _header(header_id, "Memory", subtitle="BrainCell and episodic layer statistics"),
            GridViewCards(id=cards_id, cards=cards, presentation="panel"),
            nodes_table,
            source_table,
            events_table,
        ),
        layout=GridViewLayout(
            root=GridViewArea(
                id="root",
                type="stack",
                blocks=(header_id, cards_id),
                areas=(
                    GridViewArea(id="nodes_card", type="table-card", blocks=(nodes_id,)),
                    GridViewArea(
                        id="source_types_card", type="table-card", blocks=(source_types_id,)
                    ),
                    GridViewArea(id="events_card", type="table-card", blocks=(events_id,)),
                ),
            ),
        ),
    )


def build_memory_events_spec(ctx: MemoryEventsContext) -> GridViewSpec:
    header_id = "memory_events_header"
    table_id = "memory_events_table"
    table = GridViewTable(
        id=table_id,
        backend="simple",
        columns=(
            GridViewColumn(id="data_type", label="Type", field="data_type"),
            GridViewColumn(id="user_id", label="User", field="user_id"),
            GridViewColumn(id="tenant_id", label="Tenant", field="tenant_id"),
            GridViewColumn(id="created_at", label="Time", field="created_at", type="datetime"),
            GridViewColumn(id="content", label="Content", field="content"),
        ),
        rows=tuple(memory_events_rows(ctx["events"])),
        empty_message="No memory events.",
        striped=True,
    )
    return GridViewSpec(
        id="forge_memory_events",
        blocks=(_header(header_id, "Memory Events"), table),
        layout=GridViewLayout(
            root=GridViewArea(
                id="root",
                type="stack",
                blocks=(header_id,),
                areas=(GridViewArea(id="card", type="table-card", blocks=(table_id,)),),
            ),
        ),
    )


def build_trace_detail_spec(ctx: TraceDetailContext) -> GridViewSpec:
    header_id = "trace_detail_header"
    body_id = "trace_detail_body"
    trace_id = as_str(ctx["trace_id"])
    template_ctx = to_json_object(
        {key: value for key, value in ctx.items() if key not in {"request", "active_nav", "title"}}
    )
    return GridViewSpec(
        id="forge_trace_detail",
        blocks=(
            _header(header_id, "Trace Detail", subtitle=trace_id[:12] + "…" if trace_id else "—"),
            GridViewTemplate(
                id=body_id,
                mode="file",
                template="dashboard/grid_templates/trace_detail_body.html",
                context=template_ctx,
            ),
        ),
        layout=GridViewLayout(
            root=GridViewArea(id="root", type="stack", blocks=(header_id, body_id)),
        ),
    )


def build_agent_hierarchy_spec(ctx: AgentHierarchyContext) -> GridViewSpec:
    header_id = "hierarchy_header"
    body_id = "hierarchy_body"
    template_ctx = to_json_object(
        {key: value for key, value in ctx.items() if key not in {"request", "active_nav", "title"}}
    )
    return GridViewSpec(
        id="forge_agent_hierarchy",
        blocks=(
            _header(header_id, "Agent Hierarchy", subtitle="Provenance tree visualization"),
            GridViewTemplate(
                id=body_id,
                mode="file",
                template="dashboard/grid_templates/agent_hierarchy_body.html",
                context=template_ctx,
            ),
        ),
        layout=GridViewLayout(
            root=GridViewArea(id="root", type="stack", blocks=(header_id, body_id)),
        ),
    )


__all__ = [
    "build_agent_detail_spec",
    "build_agent_hierarchy_spec",
    "build_agents_spec",
    "build_event_detail_spec",
    "build_events_spec",
    "build_index_spec",
    "build_memory_events_spec",
    "build_memory_stats_spec",
    "build_trace_detail_spec",
    "build_traces_spec",
]

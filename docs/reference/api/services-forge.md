# ContextForge

Generated from Python AST and docstrings with Griffe.

Component: `services-forge`
Package: `contextunity.forge`
Code path: `services/forge`
Role: Observability dashboards (GridViewSpec) and unified MCP devtools surface.

Modules: `66`  
Public classes/functions/methods: `198`

## `contextunity.forge`

Path: `services/forge/src/contextunity/forge/__init__.py`

ContextForge — consolidated view + workshop service.

## `contextunity.forge.__main__`

Path: `services/forge/src/contextunity/forge/__main__.py`

ContextForge entrypoint — HTTP (uvicorn), MCP, or operational CLI.

### Function `main`

```python
main() -> None
```

Start Forge HTTP server, MCP process, or operational CLI.

## `contextunity.forge.app`

Path: `services/forge/src/contextunity/forge/app.py`

ContextForge ASGI application — Starlette with dashboard routes.

### Function `healthz`

```python
healthz(request: Request) -> JSONResponse
```

Health-check endpoint — always 200 OK.

### Function `lifespan`

```python
lifespan(_app: Starlette) -> AsyncGenerator[{'cls': 'ExprTuple', 'elements': ['None', 'None'], 'implicit': True}]
```

Log Brain target; operator bearer comes from env (CLI local up or standalone).

## `contextunity.forge.auth`

Path: `services/forge/src/contextunity/forge/auth/__init__.py`

Forge authentication — operator bearer only (no local token mint).

## `contextunity.forge.auth.bootstrap`

Path: `services/forge/src/contextunity/forge/auth/bootstrap.py`

Apply operator bearer from env into Forge HTTP session.

### Function `apply_env_bootstrap_session`

```python
apply_env_bootstrap_session(request: Request, config: ForgeConfig) -> bool
```

Seed session from env only for loopback-local CLI handoff.

## `contextunity.forge.auth.login`

Path: `services/forge/src/contextunity/forge/auth/login.py`

Forge dashboard login — paste operator bearer into session.

### Function `login_page`

```python
login_page(request: Request) -> Response
```

Render the dashboard login form.

### Function `login_routes`

```python
login_routes() -> list[Route]
```

Starlette routes for login/logout.

### Function `login_submit`

```python
login_submit(request: Request) -> Response
```

Validate pasted bearer and establish a browser session.

### Function `logout`

```python
logout(request: Request) -> Response
```

Clear the dashboard session.

## `contextunity.forge.auth.mcp`

Path: `services/forge/src/contextunity/forge/auth/mcp.py`

Forge MCP HTTP bearer / ContextToken gate (WS-3).

### Class `ForgeMcpAuthMiddleware`

```python
class ForgeMcpAuthMiddleware
```

Enforce :func:`check_mcp_tool_access` on every HTTP tool call.

### Function `check_mcp_tool_access`

```python
check_mcp_tool_access(bearer: str | None, tool_name: str) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'check_mcp_tool_access', 'name': 'bool'}, {'cls': 'ExprName', 'member': 'check_mcp_tool_access', 'name': 'str'}], 'implicit': True}]
```

Check if the caller may invoke ``tool_name`` over HTTP transport.

### Function `verify_mcp_bearer`

```python
verify_mcp_bearer(bearer: str | None) -> object | None
```

Verify an HTTP MCP bearer token and return the ContextToken.

## `contextunity.forge.auth.mcp.ForgeMcpAuthMiddleware`

Path: `services/forge/src/contextunity/forge/auth/mcp.py`

### Function `on_call_tool`

```python
on_call_tool(context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_call_tool', 'name': 'CallToolRequestParams'}, {'cls': 'ExprName', 'member': 'on_call_tool', 'name': 'ToolResult'}], 'implicit': True}]) -> ToolResult
```

## `contextunity.forge.auth.middleware`

Path: `services/forge/src/contextunity/forge/auth/middleware.py`

Forge HTTP ContextToken middleware — operator bearer only.

### Class `ForgeAuthMiddleware`

```python
class ForgeAuthMiddleware
```

Starlette middleware — operator bearer from env bootstrap or session.

### Function `get_token_from_request`

```python
get_token_from_request(request: Request) -> ContextToken | None
```

Retrieve the pre-verified token attached by ``ForgeAuthMiddleware``.

### Function `verify_grpc_token`

```python
verify_grpc_token(bearer: str, config: ForgeConfig | None = None) -> ContextToken | None
```

Verify or parse an operator bearer string.

## `contextunity.forge.auth.middleware.ForgeAuthMiddleware`

Path: `services/forge/src/contextunity/forge/auth/middleware.py`

### Function `dispatch`

```python
dispatch(request: Request, call_next: _RequestHandler) -> Response
```

## `contextunity.forge.auth.operator_bearer`

Path: `services/forge/src/contextunity/forge/auth/operator_bearer.py`

Operator bearer resolution — single path for HTTP dashboard, Brain admin, and MCP.

### Function `resolve_context_token_from_bearer`

```python
resolve_context_token_from_bearer(bearer: str, config: ForgeConfig) -> ContextToken | None
```

Verify an operator bearer and return its ContextToken.

### Function `resolve_operator_bearer_string`

```python
resolve_operator_bearer_string() -> str
```

Return operator bearer from request context or process env.

### Function `resolve_operator_context_token`

```python
resolve_operator_context_token(config: ForgeConfig) -> ContextToken | None
```

Resolve token for the active operator bearer (env or HTTP request context).

### Function `set_request_operator_bearer`

```python
set_request_operator_bearer(bearer: str | None) -> None
```

Bind the active HTTP request bearer (middleware).

## `contextunity.forge.auth.session_keys`

Path: `services/forge/src/contextunity/forge/auth/session_keys.py`

Forge HTTP session keys.

## `contextunity.forge.cli`

Path: `services/forge/src/contextunity/forge/cli/__init__.py`

ContextForge operational CLI — status, traces, memory, events.

## `contextunity.forge.cli.app`

Path: `services/forge/src/contextunity/forge/cli/app.py`

Typer app for contextunity-forge operational commands.

## `contextunity.forge.cli.events`

Path: `services/forge/src/contextunity/forge/cli/events.py`

forge events — AdminSearchEpisodes.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.memory`

Path: `services/forge/src/contextunity/forge/cli/memory.py`

forge memory — AdminGetMemoryLayerStats.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.status`

Path: `services/forge/src/contextunity/forge/cli/status.py`

forge status — ListTenants + AdminGetAnalyticsSummary.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.traces`

Path: `services/forge/src/contextunity/forge/cli/traces.py`

forge traces — AdminSearchTraces / AdminGetSessionTraces.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.config`

Path: `services/forge/src/contextunity/forge/config.py`

Forge service configuration.

### Class `ForgeConfig`

```python
class ForgeConfig
```

ContextForge service configuration.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> ForgeConfig
```

Load forge config through the unified config loader.

### Function `validate_http_runtime_security`

```python
validate_http_runtime_security(host: str, config: ForgeConfig) -> None
```

Fail closed for network-exposed Forge HTTP startup.

## `contextunity.forge.dashboard`

Path: `services/forge/src/contextunity/forge/dashboard/__init__.py`

ContextForge dashboard subpackage — Forge Mode observability (WS-3 + WS-4).

## `contextunity.forge.dashboard.assets`

Path: `services/forge/src/contextunity/forge/dashboard/assets.py`

GridViewSpec static asset helpers for Starlette (no Django static tag).

### Function `grid_asset_flags`

```python
grid_asset_flags(spec: GridViewSpec) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grid_asset_flags', 'name': 'str'}, {'cls': 'ExprName', 'member': 'grid_asset_flags', 'name': 'bool'}], 'implicit': True}]
```

Return which optional grid-view bundles a spec needs.

### Function `grid_css_tags`

```python
grid_css_tags(load_ag_grid: bool = False) -> str
```

### Function `grid_js_tags`

```python
grid_js_tags(load_charts: bool = False, load_ag_grid: bool = False, preferences_url: str = '', i18n_catalog_json: str = '{}') -> str
```

## `contextunity.forge.dashboard.context_types`

Path: `services/forge/src/contextunity/forge/dashboard/context_types.py`

Typed dashboard page contexts (builders → specs/routes).

### Class `AgentDetailContext`

```python
class AgentDetailContext
```

### Class `AgentHierarchyContext`

```python
class AgentHierarchyContext
```

### Class `AgentStats`

```python
class AgentStats
```

### Class `AgentsListContext`

```python
class AgentsListContext
```

### Class `ChartDataPayload`

```python
class ChartDataPayload
```

### Class `EventDetailContext`

```python
class EventDetailContext
```

### Class `EventsSearchContext`

```python
class EventsSearchContext
```

### Class `ExecutionRow`

```python
class ExecutionRow
```

### Class `IndexContext`

```python
class IndexContext
```

### Class `MemoryEventsContext`

```python
class MemoryEventsContext
```

### Class `MemoryStatsContext`

```python
class MemoryStatsContext
```

### Class `TraceDetailContext`

```python
class TraceDetailContext
```

### Class `TracesSearchContext`

```python
class TracesSearchContext
```

## `contextunity.forge.dashboard.filters`

Path: `services/forge/src/contextunity/forge/dashboard/filters.py`

Jinja2 template filters for Forge dashboards.

### Function `eq`

```python
eq(value: object, arg: object) -> bool
```

Safe string equality for templates (Django ``eq`` filter compat).

### Function `floatformat`

```python
floatformat(value: object, digits: int = 2) -> str
```

Format a number with fixed decimal places (Django ``floatformat`` compat).

### Function `format_fixed`

```python
format_fixed(value: object, digits: int = 6) -> str
```

Format a float for cost display (Django ``stringformat:".Nf"`` compat).

### Function `format_ms`

```python
format_ms(value: object) -> str
```

Format milliseconds as a human duration (``42616 → '42.6s'``, ``7 → '7ms'``).

### Function `human_date`

```python
human_date(value: object) -> str
```

Format an ISO date/datetime as ``'14 Feb 2026, 17:59:01.945'``.

### Function `json_script`

```python
json_script(value: object, element_id: str) -> Markup
```

Emit a ``<script type="application/json">`` tag (Django ``json_script`` compat).

### Function `pprint_json`

```python
pprint_json(value: object) -> str
```

Format a dict or list as indented JSON.

### Function `truncate_id`

```python
truncate_id(value: object, length: int = 12) -> str
```

Truncate a UUID-like string to ``length`` chars + ellipsis.

### Function `truncatechars`

```python
truncatechars(value: object, max_length: int = 300) -> str
```

Truncate a string to ``max_length`` chars (Django ``truncatechars`` compat).

## `contextunity.forge.dashboard.grid_i18n`

Path: `services/forge/src/contextunity/forge/dashboard/grid_i18n.py`

English GridViewSpec chrome strings for Forge (no Django gettext).

### Function `forge_grid_translate`

```python
forge_grid_translate(key: str) -> str
```

## `contextunity.forge.dashboard.host`

Path: `services/forge/src/contextunity/forge/dashboard/host.py`

Forge GridViewHost — Starlette request adapter with SQLite prefs.

### Class `ForgeGridViewHost`

```python
class ForgeGridViewHost
```

Starlette host with SQLite prefs and Jinja2 host-template rendering.

### Class `SqlitePrefs`

```python
class SqlitePrefs
```

SQLite-backed grid preference storage (replaces in-process MemoryPrefs).

### Function `default_sqlite_prefs`

```python
default_sqlite_prefs() -> SqlitePrefs
```

Process singleton SqlitePrefs under Forge data_dir.

## `contextunity.forge.dashboard.host.ForgeGridViewHost`

Path: `services/forge/src/contextunity/forge/dashboard/host.py`

### Function `current_subject_id`

```python
current_subject_id() -> str | None
```

### Function `render_host_template`

```python
render_host_template(name: str, context: JsonObject) -> str
```

### Function `template_exists`

```python
template_exists(name: str) -> bool
```

### Function `translate`

```python
translate(key: str) -> str
```

### Function `url_for`

```python
url_for(route: str, params: str = {}) -> str
```

Map grid-view logical routes to Forge Starlette named routes.

## `contextunity.forge.dashboard.host.SqlitePrefs`

Path: `services/forge/src/contextunity/forge/dashboard/host.py`

### Function `get`

```python
get(subject_id: str, grid_id: str) -> GridPrefs
```

### Function `save`

```python
save(subject_id: str, grid_id: str, prefs: GridPrefs) -> None
```

## `contextunity.forge.dashboard.jinja_env`

Path: `services/forge/src/contextunity/forge/dashboard/jinja_env.py`

Shared Jinja2 environment for Forge dashboard templates.

### Function `dashboard_templates`

```python
dashboard_templates() -> Jinja2Templates
```

### Function `make_jinja_env`

```python
make_jinja_env() -> Environment
```

## `contextunity.forge.dashboard.json_convert`

Path: `services/forge/src/contextunity/forge/dashboard/json_convert.py`

Convert dashboard values to grid-view-spec JsonObject / JsonValue.

### Function `json_object_row`

```python
json_object_row(fields: JsonValue = {}) -> JsonObject
```

Construct one table row with explicit JSON-safe fields.

### Function `object_list`

```python
object_list(raw: object) -> list[object]
```

### Function `to_json_object`

```python
to_json_object(mapping: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'to_json_object', 'name': 'str'}, {'cls': 'ExprName', 'member': 'to_json_object', 'name': 'object'}], 'implicit': True}]) -> JsonObject
```

Build a JsonObject from a loose string-keyed mapping.

### Function `to_json_value`

```python
to_json_value(value: object) -> JsonValue
```

Coerce a dashboard value into a JSON-serializable grid JsonValue.

## `contextunity.forge.dashboard.pages`

Path: `services/forge/src/contextunity/forge/dashboard/pages/__init__.py`

ContextForge dashboard page builders — placeholder context generators.

## `contextunity.forge.dashboard.pages.agent_traces`

Path: `services/forge/src/contextunity/forge/dashboard/pages/agent_traces.py`

Trace filtering and execution stats for agent detail pages.

### Function `build_agent_executions`

```python
build_agent_executions(agent_traces: list[JsonDict], limit: int = 20) -> list[ExecutionRow]
```

Map trace rows to execution table rows for agent detail.

### Function `build_agent_stats`

```python
build_agent_stats(agent: AgentRecord, agent_traces: list[JsonDict]) -> AgentStats
```

Aggregate execution stats from trace rows.

### Function `filter_traces_for_agent`

```python
filter_traces_for_agent(agent_id: str, traces: list[JsonDict]) -> list[JsonDict]
```

Return traces belonging to the registered agent (exact or fuzzy match).

### Function `filter_traces_for_hierarchy`

```python
filter_traces_for_hierarchy(trace_id: str, traces: list[JsonDict]) -> list[JsonDict]
```

Return traces in the same session or matching trace id.

### Function `trace_agent_parts`

```python
trace_agent_parts(agent_id: object) -> set[str]
```

Return non-generic colon segments from an agent id.

## `contextunity.forge.dashboard.pages.builders`

Path: `services/forge/src/contextunity/forge/dashboard/pages/builders.py`

ContextForge dashboard page context builders.

### Function `agent_detail_context`

```python
agent_detail_context(pk: int, store: 'AgentStore | None' = None, client: 'BrainAdminClient | None' = None) -> AgentDetailContext
```

Agent detail page context.

### Function `agent_hierarchy_context`

```python
agent_hierarchy_context(trace_id: str | None = None, client: 'BrainAdminClient | None' = None) -> AgentHierarchyContext
```

Agent hierarchy visualization page context.

### Function `agents_list_context`

```python
agents_list_context(store: 'AgentStore | None' = None) -> AgentsListContext
```

Agents list page context.

### Function `chart_data_payload`

```python
chart_data_payload(client: 'BrainAdminClient | None' = None) -> ChartDataPayload
```

Chart data API payload from analytics traces_per_hour.

### Function `event_detail_context`

```python
event_detail_context(event_id: str, client: 'BrainAdminClient | None' = None) -> EventDetailContext
```

Event detail page context.

### Function `events_search_context`

```python
events_search_context(client: 'BrainAdminClient | None' = None) -> EventsSearchContext
```

Events search page context.

### Function `index_context`

```python
index_context(client: 'BrainAdminClient | None' = None, store: 'AgentStore | None' = None) -> IndexContext
```

Dashboard index page context.

### Function `memory_events_context`

```python
memory_events_context(client: 'BrainAdminClient | None' = None) -> MemoryEventsContext
```

Memory events page context.

### Function `memory_stats_context`

```python
memory_stats_context(client: 'BrainAdminClient | None' = None) -> MemoryStatsContext
```

Memory stats page context.

### Function `trace_detail_context`

```python
trace_detail_context(trace_id: str, client: 'BrainAdminClient | None' = None) -> TraceDetailContext
```

Trace detail page context.

### Function `traces_search_context`

```python
traces_search_context(client: 'BrainAdminClient | None' = None, time_range: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_TRACE_TIME_RANGE'}, tenant_id: str = '', agent_id: str = '', graph_name: str = '', user_id: str = '', session_id: str = '', service: str = '') -> TracesSearchContext
```

Traces search page context.

## `contextunity.forge.dashboard.pages.cost`

Path: `services/forge/src/contextunity/forge/dashboard/pages/cost.py`

Cost estimation helpers for trace token usage (ported from view helpers).

### Function `estimate_cost`

```python
estimate_cost(model_key: str, input_tokens: int, output_tokens: int) -> float
```

Estimate USD cost for a trace based on model and token counts.

### Function `estimate_trace_cost`

```python
estimate_trace_cost(trace: JsonDict) -> float
```

Estimate USD cost for a single trace.

## `contextunity.forge.dashboard.pages.hierarchy`

Path: `services/forge/src/contextunity/forge/dashboard/pages/hierarchy.py`

Agent hierarchy tree builder (ported from Django view agents.py).

### Function `build_agent_hierarchy`

```python
build_agent_hierarchy(events: list[JsonDict]) -> JsonDict
```

Build agent hierarchy tree from trace records.

## `contextunity.forge.dashboard.pages.rows`

Path: `services/forge/src/contextunity/forge/dashboard/pages/rows.py`

Convert dashboard page context dicts into GridViewSpec table rows.

### Function `agents_rows`

```python
agents_rows(agents: list[AgentRecord]) -> list[JsonObject]
```

### Function `events_rows`

```python
events_rows(events: list[JsonDict]) -> list[JsonObject]
```

### Function `knowledge_rows`

```python
knowledge_rows(nodes: list[JsonDict]) -> list[JsonObject]
```

### Function `memory_events_rows`

```python
memory_events_rows(events: list[JsonDict]) -> list[JsonObject]
```

### Function `tool_usage_rows`

```python
tool_usage_rows(tool_usage: JsonDict) -> list[JsonObject]
```

### Function `traces_rows`

```python
traces_rows(traces: list[JsonDict]) -> list[JsonObject]
```

## `contextunity.forge.dashboard.pages.specs`

Path: `services/forge/src/contextunity/forge/dashboard/pages/specs.py`

GridViewSpec builders for ContextForge dashboard pages (WS-4).

### Function `build_agent_detail_spec`

```python
build_agent_detail_spec(ctx: AgentDetailContext) -> GridViewSpec
```

### Function `build_agent_hierarchy_spec`

```python
build_agent_hierarchy_spec(ctx: AgentHierarchyContext) -> GridViewSpec
```

### Function `build_agents_spec`

```python
build_agents_spec(ctx: AgentsListContext) -> GridViewSpec
```

### Function `build_event_detail_spec`

```python
build_event_detail_spec(ctx: EventDetailContext) -> GridViewSpec
```

### Function `build_events_spec`

```python
build_events_spec(ctx: EventsSearchContext) -> GridViewSpec
```

### Function `build_index_spec`

```python
build_index_spec(ctx: IndexContext) -> GridViewSpec
```

### Function `build_memory_events_spec`

```python
build_memory_events_spec(ctx: MemoryEventsContext) -> GridViewSpec
```

### Function `build_memory_stats_spec`

```python
build_memory_stats_spec(ctx: MemoryStatsContext) -> GridViewSpec
```

### Function `build_trace_detail_spec`

```python
build_trace_detail_spec(ctx: TraceDetailContext) -> GridViewSpec
```

### Function `build_traces_spec`

```python
build_traces_spec(ctx: TracesSearchContext) -> GridViewSpec
```

## `contextunity.forge.dashboard.pages.tokens`

Path: `services/forge/src/contextunity/forge/dashboard/pages/tokens.py`

Resolve token counts from trace payloads (token_usage + metadata.steps).

### Function `apply_resolved_tokens_to_trace`

```python
apply_resolved_tokens_to_trace(trace: JsonDict) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'apply_resolved_tokens_to_trace', 'name': 'int'}, {'cls': 'ExprName', 'member': 'apply_resolved_tokens_to_trace', 'name': 'int'}, {'cls': 'ExprName', 'member': 'apply_resolved_tokens_to_trace', 'name': 'int'}], 'implicit': True}]
```

Normalize ``token_usage`` + display fields on ``trace``; return token triple.

### Function `format_tokens_display`

```python
format_tokens_display(inp: int, out: int, total: int) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'format_tokens_display', 'name': 'str'}, {'cls': 'ExprName', 'member': 'format_tokens_display', 'name': 'str'}], 'implicit': True}]
```

Build list-cell display strings ``(primary, detail)``.

### Function `resolve_trace_token_totals`

```python
resolve_trace_token_totals(trace: JsonDict) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_trace_token_totals', 'name': 'int'}, {'cls': 'ExprName', 'member': 'resolve_trace_token_totals', 'name': 'int'}, {'cls': 'ExprName', 'member': 'resolve_trace_token_totals', 'name': 'int'}], 'implicit': True}]
```

Return ``(input_tokens, output_tokens, total_tokens)`` for a trace row.

## `contextunity.forge.dashboard.pages.trace_view`

Path: `services/forge/src/contextunity/forge/dashboard/pages/trace_view.py`

Pure trace-detail transform functions (ported from Django view detail.py).

### Function `build_trace_detail_context`

```python
build_trace_detail_context(trace: JsonDict | None, trace_id: str, related_episodes: list[JsonDict] | None = None, related_knowledge: list[JsonDict] | None = None, session_traces: list[JsonDict] | None = None, redis_state: JsonDict | None = None) -> TraceDetailContext
```

Build the same context dict Django's trace_detail() produced.

### Function `enrich_steps`

```python
enrich_steps(steps: list[JsonDict], trace: JsonDict, prompt_versions: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'enrich_steps', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'enrich_steps', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'enrich_steps', 'name': 'str'}}], 'implicit': True}]) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'enrich_steps', 'name': 'int'}, {'cls': 'ExprName', 'member': 'enrich_steps', 'name': 'int'}, {'cls': 'ExprName', 'member': 'enrich_steps', 'name': 'float'}], 'implicit': True}]
```

Calculate totals and inject visual helper properties into steps.

### Function `walk_flow`

```python
walk_flow(steps: list[JsonDict], messages_flow: list[JsonDict]) -> None
```

Recursively walk the exec tree to reconstruct conversation messages.

## `contextunity.forge.dashboard.prefs`

Path: `services/forge/src/contextunity/forge/dashboard/prefs.py`

Grid column-preset persistence for Forge (Starlette POST).

### Function `save_grid_prefs`

```python
save_grid_prefs(request: Request) -> JSONResponse
```

POST /grid/preferences/ — persist named column presets (SqlitePrefs).

## `contextunity.forge.dashboard.render`

Path: `services/forge/src/contextunity/forge/dashboard/render.py`

Render Forge dashboard pages through grid-view-spec.

### Function `render_dashboard_page`

```python
render_dashboard_page(request: Request, spec: GridViewSpec, rows: Sequence[RowDict], page_title: str, active_nav: str, page_layout: str = 'dashboard') -> Response
```

Build a base-wrapped HTML page from a GridViewSpec.

## `contextunity.forge.dashboard.routes`

Path: `services/forge/src/contextunity/forge/dashboard/routes.py`

ContextForge dashboard HTTP routes — GridViewSpec + Starlette.

### Function `agent_detail`

```python
agent_detail(request: Request) -> JSONResponse | object
```

Agent detail page — GET /agents/{pk:int}/

### Function `agent_hierarchy`

```python
agent_hierarchy(request: Request) -> JSONResponse | object
```

Agent hierarchy visualization — GET /agents/hierarchy/[{trace_id}/]

### Function `agents_list`

```python
agents_list(request: Request) -> JSONResponse | object
```

Agents list page — GET /agents/

### Function `chart_data`

```python
chart_data(request: Request) -> JSONResponse
```

/api/chart-data/ — JSON payload for frontend charts.

### Function `dashboard_index`

```python
dashboard_index(request: Request) -> JSONResponse | object
```

Dashboard index page — GET /

### Function `event_detail`

```python
event_detail(request: Request) -> JSONResponse | object
```

Event detail page — GET /events/{event_id}/

### Function `events_search`

```python
events_search(request: Request) -> JSONResponse | object
```

Events search page — GET /events/

### Function `memory_events`

```python
memory_events(request: Request) -> JSONResponse | object
```

Memory events page — GET /memory/events/

### Function `memory_stats`

```python
memory_stats(request: Request) -> JSONResponse | object
```

Memory stats page — GET /memory/

### Function `trace_detail`

```python
trace_detail(request: Request) -> JSONResponse | object
```

Trace detail page — GET /traces/{trace_id}/

### Function `traces_search`

```python
traces_search(request: Request) -> JSONResponse | object
```

Traces search page — GET /traces/

## `contextunity.forge.data`

Path: `services/forge/src/contextunity/forge/data/__init__.py`

ContextForge data subpackage — BrainDataClient gRPC wrappers (WS-8).

## `contextunity.forge.data.brain_admin_client`

Path: `services/forge/src/contextunity/forge/data/brain_admin_client.py`

Forge Brain Admin gRPC client (WS-8).

### Class `BrainAdminClient`

```python
class BrainAdminClient
```

Async client for Brain Admin RPCs (WS-8).

## `contextunity.forge.data.brain_admin_client.BrainAdminClient`

Path: `services/forge/src/contextunity/forge/data/brain_admin_client.py`

### Function `admin_get_memory_layer_stats`

```python
admin_get_memory_layer_stats(tenant_id: str | None = None, layer: str | None = None) -> JsonDict
```

Cross-tenant memory layer stats.

### Function `admin_get_system_analytics`

```python
admin_get_system_analytics(tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Cross-tenant system analytics aggregates.

### Function `admin_get_trace_details`

```python
admin_get_trace_details(trace_id: str) -> JsonDict | None
```

Get full trace details by ID (cross-tenant).

### Function `admin_search_traces`

```python
admin_search_traces(tenant_id: str | None = None, service: str | None = None, agent_id: str | None = None, status: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant trace search.

### Function `close`

```python
close() -> None
```

Close the underlying gRPC channel.

### Function `get_analytics_summary`

```python
get_analytics_summary(tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Rich analytics summary with per-hour breakdown, token costs, tool usage.

### Function `get_filter_options`

```python
get_filter_options(tenant_id: str | None = None) -> JsonDict
```

Distinct filter values from agent_traces (for admin UI dropdowns).

### Function `get_knowledge_nodes`

```python
get_knowledge_nodes(tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List knowledge_nodes with optional tenant/kind filter (cross-tenant).

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

Fetch episodic_events related to a trace by trace_id (cross-tenant).

### Function `get_session_traces`

```python
get_session_traces(session_id: str, tenant_id: str | None = None) -> list[JsonDict]
```

Fetch all traces for a given session_id (cross-tenant, admin-only).

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants the caller may administer.

### Function `search_episodes`

```python
search_episodes(tenant_id: str | None = None, user_id: str | None = None, session_id: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant episodic event search with pagination.

## `contextunity.forge.lab`

Path: `services/forge/src/contextunity/forge/lab/__init__.py`

ContextForge lab subpackage — Lab Mode / developer tooling (WS-2).

## `contextunity.forge.lab.brain_client`

Path: `services/forge/src/contextunity/forge/lab/brain_client.py`

Shared BrainClient factory using the operator bearer.

### Function `brain_client_from_operator_bearer`

```python
brain_client_from_operator_bearer(label: str = 'forge') -> BrainClient
```

Build BrainClient using CU_FORGE_BOOTSTRAP_BEARER / request bearer.

## `contextunity.forge.lab.cli`

Path: `services/forge/src/contextunity/forge/lab/cli.py`

contextunity.forge lab CLI entry point.

### Function `compile_yaml`

```python
compile_yaml(blueprint: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'str'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': "'Path to the YAML blueprint file'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], 'implicit': True}], output: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'str'}, {'arguments': ["'--output'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output directory'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = 'compiled') -> None
```

Compile a YAML blueprint into Python code.

### Function `serve_mcp`

```python
serve_mcp(http: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'bool'}, {'arguments': ["'--http'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start MCP server in streamable-http mode'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = False, sse: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'bool'}, {'arguments': ["'--sse'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start MCP server in SSE mode'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = False) -> None
```

Start the unified Forge MCP server (stdio mode by default).

### Function `setup_logging`

```python
setup_logging(level: str = 'INFO') -> None
```

Setup logging configuration.

## `contextunity.forge.lab.compiler`

Path: `services/forge/src/contextunity/forge/lab/compiler/__init__.py`

ContextForge lab compiler subpackage — Blueprint YAML → Python code.

## `contextunity.forge.lab.compiler.codegen`

Path: `services/forge/src/contextunity/forge/lab/compiler/codegen.py`

Code gen orchestrator for parsing Pipeline models into code.

### Function `generate_code`

```python
generate_code(pipeline: Pipeline) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_code', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_code', 'name': 'str'}], 'implicit': True}]
```

Generate Python files from a Pipeline model.

## `contextunity.forge.lab.compiler.parser`

Path: `services/forge/src/contextunity/forge/lab/compiler/parser.py`

Parse Workshop Blueprint YAML into structured Pipeline model.

### Class `Infrastructure`

```python
class Infrastructure
```

### Class `Pipeline`

```python
class Pipeline
```

Workshop Blueprint — the compiled schema of a pipeline.

### Class `Schedule`

```python
class Schedule
```

### Class `Stage`

```python
class Stage
```

### Function `parse_blueprint`

```python
parse_blueprint(yaml_content: str) -> Pipeline
```

Parse YAML blueprint into Pipeline model.

## `contextunity.forge.lab.core`

Path: `services/forge/src/contextunity/forge/lab/core/__init__.py`

ContextForge lab core subpackage — shared exceptions.

## `contextunity.forge.lab.core.exceptions`

Path: `services/forge/src/contextunity/forge/lab/core/exceptions.py`

Exception hierarchy for contextunity.forge.lab.

### Class `ContextForgeLabError`

```python
class ContextForgeLabError
```

Base exception for contextunity.forge.lab.

### Class `ForgeLabConnectorError`

```python
class ForgeLabConnectorError
```

Brain connectivity failure from Forge Lab.

## `contextunity.forge.lab.mcp`

Path: `services/forge/src/contextunity/forge/lab/mcp/__init__.py`

ContextForge lab MCP subpackage — tool registration.

## `contextunity.forge.lab.mcp.tools`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/__init__.py`

ContextForge lab MCP tools package.

## `contextunity.forge.lab.mcp.tools.devtools`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/devtools.py`

DevTools — filesystem and subprocess tools for ContextUnity services.

### Function `get_service_fulldoc`

```python
get_service_fulldoc(service: str) -> ServiceFulldocResult
```

Read the fulldoc file for a service (raw text, no vector search).

### Function `get_service_structure`

```python
get_service_structure(service: str, max_depth: int = 3) -> ServiceStructureResult
```

Get directory tree and key files for a service.

### Function `list_services`

```python
list_services() -> list[ServiceListing]
```

List all ContextUnity services with basic info.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register devtools tools on the MCP server.

### Function `run_ruff`

```python
run_ruff(service: str, fix: bool = False) -> RuffToolResult
```

Run ruff linter on a ContextUnity service.

### Function `run_tests`

```python
run_tests(service: str, path: str | None = None, timeout: int = 120) -> TestToolResult
```

Run pytest for a ContextUnity service.

## `contextunity.forge.lab.mcp.tools.docs`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py`

Documentation query tools — semantic search via Brain vectors.

### Function `doc_stats`

```python
doc_stats() -> JsonDict
```

Documentation index statistics.

### Function `get_doc`

```python
get_doc(source_path: str) -> JsonDict
```

Get all chunks for a doc by its source path.

### Function `list_docs`

```python
list_docs(service: str | None = None, doc_type: str | None = None) -> list[JsonDict]
```

List indexed documents grouped by source path.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register documentation query tools on the MCP server.

### Function `search_docs`

```python
search_docs(query: str, service: str | None = None, doc_type: str | None = None, limit: int = 5) -> list[JsonDict]
```

Semantic search across all indexed ContextUnity documentation.

## `contextunity.forge.lab.mcp.tools.ingestion`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/ingestion.py`

Ingestion & maintenance tools — smart indexing of documentation.

### Class `DiscoveredDoc`

```python
class DiscoveredDoc
```

### Class `RefreshStats`

```python
class RefreshStats
```

### Function `check_staleness`

```python
check_staleness() -> list[JsonDict]
```

Compare indexed docs vs filesystem to detect stale entries.

### Function `cleanup_stale`

```python
cleanup_stale(dry_run: bool = True) -> JsonDict
```

Remove vectors from Brain for deleted or moved source files.

### Function `refresh_docs`

```python
refresh_docs(service: str | None = None, force: bool = False) -> RefreshStats
```

Smart scan & re-index changed documentation.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register ingestion tools on the MCP server.

## `contextunity.forge.lab.mcp.tools.schemas`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/schemas.py`

Shared schemas for contextunity.forge.lab tools.

### Class `CleanupResult`

```python
class CleanupResult
```

Result of a cleanup op.

### Class `CommandResult`

```python
class CommandResult
```

Result of a cmd exec.

### Class `DocItem`

```python
class DocItem
```

A doc item.

### Class `DocStats`

```python
class DocStats
```

Statistics about loaded documentation.

### Class `IngestionResult`

```python
class IngestionResult
```

Result of an ingestion op.

### Class `RuffToolResult`

```python
class RuffToolResult
```

Ruff linter MCP tool result.

### Class `ServiceFulldocResult`

```python
class ServiceFulldocResult
```

Fulldoc read result.

### Class `ServiceItem`

```python
class ServiceItem
```

Information about a ContextUnity service.

### Class `ServiceListing`

```python
class ServiceListing
```

Service dir listing entry.

### Class `ServiceStructureResult`

```python
class ServiceStructureResult
```

Directory tree for a service.

### Class `StalenessItem`

```python
class StalenessItem
```

A stale file record.

### Class `TestToolResult`

```python
class TestToolResult
```

Pytest MCP tool result.

## `contextunity.forge.mcp`

Path: `services/forge/src/contextunity/forge/mcp/__init__.py`

ContextForge mcp subpackage — unified FastMCP server (WS-2 + WS-3).

## `contextunity.forge.mcp.server`

Path: `services/forge/src/contextunity/forge/mcp/server.py`

ContextForge unified MCP server — Documentation, DevTools, and Forge read tools.

### Function `run`

```python
run(transport: str = 'stdio', port: int | None = None, host: str | None = None) -> None
```

Run the unified Forge MCP server.

## `contextunity.forge.mcp.tools`

Path: `services/forge/src/contextunity/forge/mcp/tools/__init__.py`

Forge MCP tool modules.

## `contextunity.forge.mcp.tools.observability`

Path: `services/forge/src/contextunity/forge/mcp/tools/observability.py`

Forge MCP observability tools — Brain Admin RPC wrappers (WS-3).

### Function `get_analytics_summary`

```python
get_analytics_summary(tenant_id: str | None = None, hours: int | None = 24) -> JsonDict
```

Rich analytics summary (AdminGetAnalyticsSummary).

### Function `get_filter_options`

```python
get_filter_options(tenant_id: str | None = None) -> JsonDict
```

Distinct filter values for admin UI dropdowns (AdminGetFilterOptions).

### Function `get_knowledge_nodes`

```python
get_knowledge_nodes(tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List knowledge nodes (AdminGetKnowledgeNodes).

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(tenant_id: str | None = None) -> JsonDict
```

Memory layer statistics (AdminGetMemoryLayerStats).

### Function `get_system_analytics`

```python
get_system_analytics(tenant_id: str | None = None, hours: int | None = 24) -> JsonDict
```

Cheap system analytics aggregates (AdminGetSystemAnalytics).

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

Get full trace details by ID (AdminGetTraceDetails).

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants visible to the admin token (ListTenants).

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register observability tools on the Forge MCP server.

### Function `search_episodes`

```python
search_episodes(tenant_id: str | None = None, user_id: str | None = None, session_id: str | None = None, hours: int | None = 24, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Search episodic events (AdminSearchEpisodes).

### Function `search_traces`

```python
search_traces(tenant_id: str | None = None, agent_id: str | None = None, hours: int | None = 24, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Search agent traces (AdminSearchTraces).

## `contextunity.forge.service`

Path: `services/forge/src/contextunity/forge/service/__init__.py`

ContextForge service subpackage — Admin gRPC servicer (WS-3).

## `contextunity.forge.store`

Path: `services/forge/src/contextunity/forge/store/__init__.py`

Forge-local SQLite stores (Agent configuration, etc.).

## `contextunity.forge.store.agents`

Path: `services/forge/src/contextunity/forge/store/agents.py`

SQLite-backed store for Agent configuration records.

### Class `AgentRecord`

```python
class AgentRecord
```

Agent configuration record.

### Class `AgentStore`

```python
class AgentStore
```

SQLite store for Agent records with thread-safe access.

### Function `default_store`

```python
default_store() -> AgentStore
```

Create a default AgentStore using the forge config data path.

## `contextunity.forge.store.agents.AgentStore`

Path: `services/forge/src/contextunity/forge/store/agents.py`

### Function `close`

```python
close() -> None
```

Close the database connection.

### Function `count`

```python
count(tenant_id: str | None = None, status: str | None = None) -> int
```

Count agents matching optional filters.

### Function `delete`

```python
delete(agent_id: str) -> bool
```

Delete an agent by ID.

### Function `get`

```python
get(agent_id: str) -> AgentRecord | None
```

Retrieve an agent by ID.

### Function `list`

```python
list(tenant_id: str | None = None, status: str | None = None, limit: int = 200, offset: int = 0) -> list[AgentRecord]
```

List agents with optional filtering.

### Function `tenants`

```python
tenants() -> list[str]
```

Get all distinct non-null tenant IDs, sorted.

### Function `upsert`

```python
upsert(record: AgentRecord) -> AgentRecord
```

Insert or update an agent record.

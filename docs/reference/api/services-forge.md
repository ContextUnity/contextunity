# ContextForge

Generated from Python AST and docstrings with Griffe.

Component: `services-forge`
Package: `contextunity.forge`
Code path: `services/forge`
Role: Observability dashboards (GridViewSpec) and unified MCP devtools surface.

Modules: `135`
Public classes/functions/methods: `408`

## `contextunity.forge`

Path: `services/forge/src/contextunity/forge/__init__.py`

ContextForge operator UI, CLI, and bounded MCP service.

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
lifespan(_app: Starlette) -> AsyncGenerator[None, None]
```

Own Forge's exact HTTP runtime registration for this ASGI lifespan.

## `contextunity.forge.auth`

Path: `services/forge/src/contextunity/forge/auth/__init__.py`

Forge authentication — operator bearer only (no local token mint).

## `contextunity.forge.auth.bootstrap`

Path: `services/forge/src/contextunity/forge/auth/bootstrap.py`

Apply a loopback-only operator bearer from env into an opaque Forge session.

### Function `apply_env_bootstrap_session`

```python
apply_env_bootstrap_session(request: Request, config: ForgeConfig) -> bool
```

Seed a loopback browser session from the local CLI bootstrap bearer.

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
check_mcp_tool_access(bearer: str | None, tool_name: str) -> tuple[bool, str]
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
on_call_tool(context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]) -> ToolResult
```

## `contextunity.forge.auth.middleware`

Path: `services/forge/src/contextunity/forge/auth/middleware.py`

Forge HTTP ContextToken middleware — operator bearer only.

### Class `ForgeAuthMiddleware`

```python
class ForgeAuthMiddleware
```

Starlette middleware — request bearer or opaque browser session only.

### Function `get_token_from_request`

```python
get_token_from_request(request: Request) -> ContextToken | None
```

Retrieve the pre-verified token attached by ``ForgeAuthMiddleware``.

### Function `verify_grpc_token`

```python
verify_grpc_token(bearer: str, *, config: ForgeConfig | None = None) -> ContextToken | None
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

### Function `reset_request_operator_bearer`

```python
reset_request_operator_bearer(token: Token[str | None]) -> None
```

Restore the bearer context that was active before a request.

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
set_request_operator_bearer(bearer: str | None) -> Token[str | None]
```

Bind the active request bearer and return its ContextVar reset token.

## `contextunity.forge.auth.session_keys`

Path: `services/forge/src/contextunity/forge/auth/session_keys.py`

Forge HTTP session keys; cookies contain no operator bearer.

## `contextunity.forge.auth.session_store`

Path: `services/forge/src/contextunity/forge/auth/session_store.py`

Server-side storage for opaque Forge dashboard sessions.

### Class `ForgeSessionStore`

```python
class ForgeSessionStore
```

Keep operator bearers server-side and expose only opaque browser IDs.

### Function `get_forge_session_store`

```python
get_forge_session_store() -> ForgeSessionStore
```

Return Forge's process-local opaque-session store.

### Function `reset_forge_session_store`

```python
reset_forge_session_store() -> None
```

Clear all process-local Forge sessions.

## `contextunity.forge.auth.session_store.ForgeSessionStore`

Path: `services/forge/src/contextunity/forge/auth/session_store.py`

### Function `clear`

```python
clear() -> None
```

Clear all state; used by process shutdown and isolated tests.

### Function `create`

```python
create(bearer: str, *, ttl_seconds: float | None = None) -> str
```

Store a verified bearer without outliving its own token lifetime.

### Function `get`

```python
get(session_id: str) -> str | None
```

Return the server-side bearer for an opaque session ID.

### Function `revoke`

```python
revoke(session_id: str) -> None
```

Invalidate an opaque browser session.

## `contextunity.forge.cli`

Path: `services/forge/src/contextunity/forge/cli/__init__.py`

ContextForge operational CLI — status, traces, memory, events.

## `contextunity.forge.cli.app`

Path: `services/forge/src/contextunity/forge/cli/app.py`

Typer app for contextunity-forge operational commands.

## `contextunity.forge.cli.conversations`

Path: `services/forge/src/contextunity/forge/cli/conversations.py`

Bounded Forge Conversation History operator query.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.debug_case`

Path: `services/forge/src/contextunity/forge/cli/debug_case.py`

Forge CLI — bounded UDB DebugCase inspection through Brain authority.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.doc_worker_lock`

Path: `services/forge/src/contextunity/forge/cli/doc_worker_lock.py`

Deprecated compatibility alias for the canonical Forge worker lock.

## `contextunity.forge.cli.docs`

Path: `services/forge/src/contextunity/forge/cli/docs.py`

Durable documentation refresh queue and worker commands.

### Function `register`

```python
register(app) -> object
```

Register documentation maintenance under ``contextunity-forge docs``.

### Function `run_worker`

```python
run_worker(*, once: bool, poll_seconds: float) -> None
```

Deprecated docs CLI alias for the canonical Forge jobs worker.

### Function `run_worker_once`

```python
run_worker_once(*, job_repository: object | None = None, job_workspace: object | None = None, job_registry: object | None = None, job_owner: str | None = None) -> bool
```

Deprecated docs CLI adapter for one generic Forge maintenance job.

## `contextunity.forge.cli.fault_spool`

Path: `services/forge/src/contextunity/forge/cli/fault_spool.py`

Read-only Forge CLI inspection for the configured Router-local FaultSpool.

### Function `register`

```python
register(app) -> tuple[object, object]
```

Register Forge read-only fault-spool commands; no replay/disposition command exists.

## `contextunity.forge.cli.jobs`

Path: `services/forge/src/contextunity/forge/cli/jobs.py`

Canonical operational CLI for Forge-local maintenance jobs.

### Function `register`

```python
register(app) -> object
```

Register canonical Forge maintenance-job operations.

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
grid_asset_flags(spec: GridViewSpec) -> dict[str, bool]
```

Return which optional grid-view bundles a spec needs.

### Function `grid_css_tags`

```python
grid_css_tags(*, load_ag_grid: bool = False) -> str
```

### Function `grid_js_tags`

```python
grid_js_tags(*, load_charts: bool = False, load_ag_grid: bool = False, preferences_url: str = '', i18n_catalog_json: str = '{}') -> str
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

### Class `ExecutionRow`

```python
class ExecutionRow
```

### Class `IndexContext`

```python
class IndexContext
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

### Function `json_script_payload`

```python
json_script_payload(value: object) -> str
```

Serialize JSON safely for embedding in a ``<script>`` element.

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
to_json_object(mapping: Mapping[str, object]) -> JsonObject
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
build_agent_executions(agent_traces: list[JsonDict], *, limit: int = 20) -> list[ExecutionRow]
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
agent_detail_context(pk: int, *, tenant_id: str = '', store: 'AgentStore | None' = None, client: 'BrainAdminClient | None' = None) -> AgentDetailContext
```

Agent detail page context scoped to the resolved tenant.

### Function `agent_hierarchy_context`

```python
agent_hierarchy_context(trace_id: str | None = None, *, tenant_id: str = '', client: 'BrainAdminClient | None' = None) -> AgentHierarchyContext
```

Agent hierarchy visualization page context scoped to the resolved tenant.

### Function `agents_list_context`

```python
agents_list_context(*, tenant_id: str = '', store: 'AgentStore | None' = None) -> AgentsListContext
```

Agents list page context scoped to the resolved tenant.

### Function `chart_data_payload`

```python
chart_data_payload(*, tenant_id: str = '', client: 'BrainAdminClient | None' = None) -> ChartDataPayload
```

Chart data API payload from analytics traces_per_hour.

### Function `index_context`

```python
index_context(*, tenant_id: str = '', client: 'BrainAdminClient | None' = None, store: 'AgentStore | None' = None) -> IndexContext
```

Dashboard index page context.

### Function `memory_stats_context`

```python
memory_stats_context(*, tenant_id: str = '', client: 'BrainAdminClient | None' = None) -> MemoryStatsContext
```

Memory stats page context.

### Function `trace_detail_context`

```python
trace_detail_context(trace_id: str, *, tenant_id: str = '', client: 'BrainAdminClient | None' = None, prompt_owner: 'PromptOwnerLookup | None' = None) -> TraceDetailContext
```

Trace detail page context scoped to the resolved tenant.

### Function `traces_search_context`

```python
traces_search_context(*, client: 'BrainAdminClient | None' = None, time_range: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_TRACE_TIME_RANGE'}, tenant_id: str = '', agent_id: str = '', graph_name: str = '', user_id: str = '', session_id: str = '', service: str = '') -> TracesSearchContext
```

Traces search page context with only canonical storage-backed filters.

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

## `contextunity.forge.dashboard.pages.debug_cases`

Path: `services/forge/src/contextunity/forge/dashboard/pages/debug_cases.py`

Distinct Forge dashboard views over Brain-owned UDB DebugCases.

### Class `DebugCaseDetailContext`

```python
class DebugCaseDetailContext
```

### Class `DebugCasesContext`

```python
class DebugCasesContext
```

### Function `build_debug_case_detail_spec`

```python
build_debug_case_detail_spec(ctx: DebugCaseDetailContext) -> GridViewSpec
```

Build one template-backed bounded case-history view.

### Function `build_debug_cases_spec`

```python
build_debug_cases_spec(ctx: DebugCasesContext) -> GridViewSpec
```

Build the distinct DebugCase list table.

### Function `debug_case_detail_context`

```python
debug_case_detail_context(*, tenant_id: str, case_id: str, history_limit: int, client: _DebugCaseReader | None = None) -> DebugCaseDetailContext
```

Load one bounded detail projection without a storage/exporter fallback.

### Function `debug_case_rows`

```python
debug_case_rows(cases: list[DebugCase]) -> list[JsonObject]
```

Render only the closed aggregate fields used by the list view.

### Function `debug_cases_context`

```python
debug_cases_context(*, tenant_id: str, state: DebugCaseState | None, minimum_fault_count: int, trace_id: str | None, graph_run_id: str | None, recurring: bool, limit: int, client: _DebugCaseReader | None = None) -> DebugCasesContext
```

Load one bounded list; Brain owns auth, tenancy and storage access.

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

### Function `cell_rows`

```python
cell_rows(nodes: list[JsonDict]) -> list[JsonObject]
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
build_agents_spec(ctx: AgentsListContext, *, rows: Sequence[JsonObject] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> GridViewSpec
```

### Function `build_index_spec`

```python
build_index_spec(ctx: IndexContext) -> GridViewSpec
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

### Function `filter_agent_rows`

```python
filter_agent_rows(rows: Sequence[JsonObject], *, tenant: str = '', status: str = '', exclude: str | None = None) -> list[JsonObject]
```

Filter agent rows by tenant/status, omitting ``exclude`` (exclude-own faceting).

## `contextunity.forge.dashboard.pages.tokens`

Path: `services/forge/src/contextunity/forge/dashboard/pages/tokens.py`

Resolve token counts from trace payloads (token_usage + metadata.steps).

### Function `apply_resolved_tokens_to_trace`

```python
apply_resolved_tokens_to_trace(trace: JsonDict) -> tuple[int, int, int]
```

Normalize ``token_usage`` + display fields on ``trace``; return token triple.

### Function `format_tokens_display`

```python
format_tokens_display(inp: int, out: int, total: int) -> tuple[str, str]
```

Build list-cell display strings ``(primary, detail)``.

### Function `resolve_trace_token_totals`

```python
resolve_trace_token_totals(trace: JsonDict) -> tuple[int, int, int]
```

Return ``(input_tokens, output_tokens, total_tokens)`` for a trace row.

## `contextunity.forge.dashboard.pages.trace_view`

Path: `services/forge/src/contextunity/forge/dashboard/pages/trace_view.py`

Pure trace-detail transform functions (ported from Django view detail.py).

### Function `build_trace_detail_context`

```python
build_trace_detail_context(trace: JsonDict | None, trace_id: str, *, related_conversation_records: list[JsonDict] | None = None, related_cells: list[JsonDict] | None = None, session_traces: list[JsonDict] | None = None, redis_state: JsonDict | None = None, prompt_lookups: Mapping[tuple[str, str], PromptLookupResult] | None = None, artifact_details: Mapping[str, JsonDict] | None = None) -> TraceDetailContext
```

Build the same context dict Django's trace_detail() produced.

### Function `enrich_steps`

```python
enrich_steps(steps: list[JsonDict], trace: JsonDict, prompt_versions: dict[str, list[str]], *, estimate_missing_cost: bool = True) -> tuple[int, int, float]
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
render_dashboard_page(request: Request, spec: GridViewSpec, rows: Sequence[RowDict], *, page_title: str, active_nav: str, page_layout: str = 'dashboard') -> Response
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

### Function `debug_case_detail`

```python
debug_case_detail(request: Request) -> JSONResponse | object
```

Bounded UDB detail — GET /debug-cases/{case_id}/.

### Function `debug_cases`

```python
debug_cases(request: Request) -> JSONResponse | object
```

Distinct bounded UDB list — GET /debug-cases/.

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
admin_get_memory_layer_stats(*, tenant_id: str | None = None, layer: MemoryLayerName | None = None) -> JsonDict
```

Cross-tenant memory layer stats.

### Function `admin_get_system_analytics`

```python
admin_get_system_analytics(*, tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Cross-tenant system analytics aggregates.

### Function `admin_get_trace_details`

```python
admin_get_trace_details(trace_id: str, *, tenant_id: str | None = None) -> JsonDict | None
```

Get trace details by ID, optionally constrained to a tenant.

### Function `admin_search_traces`

```python
admin_search_traces(*, tenant_id: str | None = None, service: str | None = None, agent_id: str | None = None, status: TraceTerminalStatus | str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant trace search with only storage-backed filters.

### Function `close`

```python
close() -> None
```

Close the underlying gRPC channel.

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Rich analytics summary with per-hour breakdown, token costs, tool usage.

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List cells with optional tenant/kind filter (cross-tenant).

### Function `get_debug_case`

```python
get_debug_case(*, tenant_id: str, case_id: str) -> DebugCase
```

Read one explicit tenant-scoped UDB case through Brain's typed RPC.

### Function `get_debug_case_detail`

```python
get_debug_case_detail(*, tenant_id: str, case_id: str, history_limit: int = 20) -> DebugCaseDetail
```

Read bounded raw-content-free history for one explicit tenant case.

### Function `get_execution_trace_artifact`

```python
get_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str) -> JsonDict
```

Read one protected model-attempt detail through Brain authority.

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None = None) -> JsonDict
```

Distinct filter values from execution traces (for admin UI dropdowns).

### Function `get_session_traces`

```python
get_session_traces(session_id: str, *, tenant_id: str | None = None) -> list[JsonDict]
```

Fetch all traces for a given session_id (cross-tenant, admin-only).

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants the caller may administer.

### Function `query_conversation_history`

```python
query_conversation_history(*, tenant_id: str, projection: ConversationProjection, user_id: str | None = None, session_id: str | None = None, graph_run_id: str | None = None, older_than_days: int | None = None, limit: int = 100, offset: int = 0) -> list[JsonDict]
```

Read one exact tenant-bound canonical Conversation History projection.

### Function `query_debug_cases`

```python
query_debug_cases(*, tenant_id: str, query: DebugCaseQuery) -> list[DebugCase]
```

Return bounded tenant-scoped DebugCases through Brain streaming RPC.

### Function `query_recurring_faults`

```python
query_recurring_faults(*, tenant_id: str, query: DebugCaseQuery) -> list[DebugCase]
```

Return bounded recurring tenant faults through Brain authority.

## `contextunity.forge.data.prompt_owner_client`

Path: `services/forge/src/contextunity/forge/data/prompt_owner_client.py`

Authorized Router prompt-owner lookup for Execution Trace evidence.

### Class `PromptLookupResult`

```python
class PromptLookupResult
```

Fail-closed result of one exact prompt-owner lookup.

### Class `PromptOwnerLookup`

```python
class PromptOwnerLookup
```

Application port for exact, operator-authorized prompt resolution.

### Class `RouterPromptOwnerClient`

```python
class RouterPromptOwnerClient
```

Resolve registered system prompts through Router ownership authority.

## `contextunity.forge.data.prompt_owner_client.PromptOwnerLookup`

Path: `services/forge/src/contextunity/forge/data/prompt_owner_client.py`

### Function `lookup_system_prompt`

```python
lookup_system_prompt(*, tenant_id: str, project_id: str, prompt_ref: str, prompt_version: str) -> PromptLookupResult
```

## `contextunity.forge.data.prompt_owner_client.RouterPromptOwnerClient`

Path: `services/forge/src/contextunity/forge/data/prompt_owner_client.py`

### Function `close`

```python
close() -> None
```

Close the Router channel owned by this client.

### Function `lookup_system_prompt`

```python
lookup_system_prompt(*, tenant_id: str, project_id: str, prompt_ref: str, prompt_version: str) -> PromptLookupResult
```

Resolve only the exact requested tenant/project/ref/version tuple.

## `contextunity.forge.data.router_fault_spool_client`

Path: `services/forge/src/contextunity/forge/data/router_fault_spool_client.py`

Forge read-only client for the Router instance-local FaultSpool operator RPCs.

### Class `RouterFaultSpoolClient`

```python
class RouterFaultSpoolClient
```

Forward Forge's operator bearer to Router read-only spool RPCs only.

## `contextunity.forge.data.router_fault_spool_client.RouterFaultSpoolClient`

Path: `services/forge/src/contextunity/forge/data/router_fault_spool_client.py`

### Function `close`

```python
close() -> None
```

Close the owned gRPC channel.

### Function `get_status`

```python
get_status() -> FaultSpoolOperatorStatus
```

Read gate-aware tenant-free status from the configured Router instance.

### Function `list_records`

```python
list_records(*, limit: int = 20) -> list[FaultSpoolOperatorRecord]
```

Read bounded sanitized rows; Forge cannot replay or dispose records.

## `contextunity.forge.documentation`

Path: `services/forge/src/contextunity/forge/documentation/__init__.py`

Forge documentation maintenance application services.

## `contextunity.forge.documentation.contracts`

Path: `services/forge/src/contextunity/forge/documentation/contracts.py`

Transport-independent documentation maintenance contracts.

### Class `DocJobResult`

```python
class DocJobResult
```

### Class `DocJobStatus`

```python
class DocJobStatus
```

## `contextunity.forge.documentation.jobs`

Path: `services/forge/src/contextunity/forge/documentation/jobs.py`

Typed documentation producers and durable Forge job handler.

### Function `enqueue_doc_delete_job`

```python
enqueue_doc_delete_job(source_paths: list[str]) -> DocJobResult
```

### Function `enqueue_doc_refresh_job`

```python
enqueue_doc_refresh_job(*, service: str | None = None, force: bool = False, paths: list[str] | None = None, deleted_source_paths: list[str] | None = None, workspace: LocalWorkspace | None = None) -> DocJobResult
```

### Function `enqueue_doc_rename_job`

```python
enqueue_doc_rename_job(from_source_path: str, replacement_path: str) -> DocJobResult
```

### Function `get_doc_job_status`

```python
get_doc_job_status(job_id: str) -> DocJobStatus
```

### Function `register_documentation_jobs`

```python
register_documentation_jobs(registry: ForgeJobRegistry, repository: ForgeJobRepository, workspace: LocalWorkspace) -> None
```

## `contextunity.forge.documentation.refresh`

Path: `services/forge/src/contextunity/forge/documentation/refresh.py`

Brain-backed documentation replacement implementation.

### Class `RefreshErrorDetail`

```python
class RefreshErrorDetail
```

### Class `RefreshRejectedDetail`

```python
class RefreshRejectedDetail
```

### Class `RefreshStats`

```python
class RefreshStats
```

### Class `RefreshUnchangedDetail`

```python
class RefreshUnchangedDetail
```

### Class `RefreshUpdatedDetail`

```python
class RefreshUpdatedDetail
```

### Function `new_refresh_stats`

```python
new_refresh_stats() -> RefreshStats
```

### Function `refresh_discovered_docs`

```python
refresh_discovered_docs(*, docs: list[DiscoveredDoc], force: bool, brain: BrainClient, tenant: str, max_file_bytes: int, workspace_root: Path, stats: RefreshStats | None = None, expected_revision: str | None = None) -> RefreshStats
```

Replace changed documentation and remove obsolete deterministic chunks.

## `contextunity.forge.documentation.service`

Path: `services/forge/src/contextunity/forge/documentation/service.py`

Documentation maintenance application services independent of MCP adapters.

### Function `discover_docs_for_refresh`

```python
discover_docs_for_refresh(service_filter: str | None = None, paths: list[str] | None = None) -> list[DiscoveredDoc]
```

### Function `documentation_tenant`

```python
documentation_tenant() -> str
```

Return the exact production documentation tenant or fail closed.

### Function `open_brain_for_refresh`

```python
open_brain_for_refresh() -> AsyncGenerator[BrainClient]
```

## `contextunity.forge.documentation.sources`

Path: `services/forge/src/contextunity/forge/documentation/sources.py`

Bounded documentation source discovery, admission, and Markdown chunking.

### Class `DiscoveredDoc`

```python
class DiscoveredDoc
```

### Function `chunk_markdown`

```python
chunk_markdown(text: str) -> list[dict[str, str]]
```

Split Markdown deterministically and guarantee bounded, lossless chunk content.

### Function `deterministic_chunk_id`

```python
deterministic_chunk_id(source_path: str, chunk_index: int) -> str
```

### Function `discover_docs`

```python
discover_docs(*, workspace_path: Path, monorepo_path: Path, librarian_roots: tuple[str, ...], service_filter: str | None = None, paths: list[str] | None = None) -> list[DiscoveredDoc]
```

Find Markdown below ContextUnity with deterministic traversal budgets.

### Function `read_document_source_bytes`

```python
read_document_source_bytes(workspace_root: Path, source_path: str, *, max_file_bytes: int) -> bytes
```

Read one bounded regular file through no-follow descriptors anchored at the workspace.

### Function `sha256_text`

```python
sha256_text(text: str) -> str
```

### Function `validate_document_content`

```python
validate_document_content(content: str) -> None
```

Reject high-confidence credential material without returning matched content.

### Function `validate_document_source_path`

```python
validate_document_source_path(source_path: str) -> None
```

Reject hidden and secret-like repository-relative documentation paths.

## `contextunity.forge.jobs`

Path: `services/forge/src/contextunity/forge/jobs/__init__.py`

Forge-local durable maintenance jobs.

## `contextunity.forge.jobs.contracts`

Path: `services/forge/src/contextunity/forge/jobs/contracts.py`

Closed contracts for Forge-local durable maintenance jobs.

### Class `ClaimedJob`

```python
class ClaimedJob
```

### Class `EnqueueResult`

```python
class EnqueueResult
```

### Class `JobEvent`

```python
class JobEvent
```

### Class `JobStatus`

```python
class JobStatus
```

### Class `SubscriptionResult`

```python
class SubscriptionResult
```

## `contextunity.forge.jobs.errors`

Path: `services/forge/src/contextunity/forge/jobs/errors.py`

Protocol-safe failures for Forge-local durable jobs.

### Class `ForgeJobCapacityError`

```python
class ForgeJobCapacityError
```

### Class `ForgeJobConflictError`

```python
class ForgeJobConflictError
```

### Class `ForgeJobHandlerError`

```python
class ForgeJobHandlerError
```

Sanitized kind-owned execution failure consumed by the generic runner.

### Class `ForgeJobInvalidArgumentError`

```python
class ForgeJobInvalidArgumentError
```

### Class `ForgeJobNotFoundError`

```python
class ForgeJobNotFoundError
```

### Class `ForgeJobStorageError`

```python
class ForgeJobStorageError
```

## `contextunity.forge.jobs.registry`

Path: `services/forge/src/contextunity/forge/jobs/registry.py`

Closed in-process handler registry for admitted Forge job kinds.

### Class `ForgeJobRegistry`

```python
class ForgeJobRegistry
```

Bind closed versioned kinds to handlers at the supervisor composition root.

## `contextunity.forge.jobs.registry.ForgeJobRegistry`

Path: `services/forge/src/contextunity/forge/jobs/registry.py`

### Function `register`

```python
register(kind: str, handler: JobHandler) -> None
```

### Function `resolve`

```python
resolve(kind: str) -> JobHandler | None
```

## `contextunity.forge.jobs.repository`

Path: `services/forge/src/contextunity/forge/jobs/repository.py`

Public compatibility facade for the decomposed Forge jobs repository.

### Class `ForgeJobRepository`

```python
class ForgeJobRepository
```

One workspace-scoped durable queue with fenced claims and subscriptions.

## `contextunity.forge.jobs.repository_admission`

Path: `services/forge/src/contextunity/forge/jobs/repository_admission.py`

Transactional admission and successor ownership for Forge jobs.

### Class `RepositoryAdmissionMixin`

```python
class RepositoryAdmissionMixin
```

## `contextunity.forge.jobs.repository_admission.RepositoryAdmissionMixin`

Path: `services/forge/src/contextunity/forge/jobs/repository_admission.py`

### Function `enqueue`

```python
enqueue(*, workspace_id: str, kind: str, resource_key: str, revision: str, payload: JsonDict, max_attempts: int = 3) -> EnqueueResult
```

### Function `replace_with_successor`

```python
replace_with_successor(claim: ClaimedJob, *, revision: str, payload: JsonDict) -> EnqueueResult
```

Atomically supersede one fenced claim and admit its latest revision.

## `contextunity.forge.jobs.repository_claims`

Path: `services/forge/src/contextunity/forge/jobs/repository_claims.py`

Claim, fencing, progress, and terminal transition ownership.

### Class `RepositoryClaimsMixin`

```python
class RepositoryClaimsMixin
```

## `contextunity.forge.jobs.repository_claims.RepositoryClaimsMixin`

Path: `services/forge/src/contextunity/forge/jobs/repository_claims.py`

### Function `assert_claim_active`

```python
assert_claim_active(claim: ClaimedJob) -> None
```

Fail closed unless the claim still owns a live fenced lease.

### Function `bind_plan`

```python
bind_plan(claim: ClaimedJob, *, plan_digest: str, items_total: int) -> None
```

Bind the first derived execution plan and reject retry-time drift.

### Function `claim`

```python
claim(*, workspace_id: str, owner: str, lease_seconds: float = 60.0) -> ClaimedJob | None
```

### Function `complete`

```python
complete(claim: ClaimedJob, *, result_code: str) -> None
```

### Function `fail`

```python
fail(claim: ClaimedJob, *, error_code: str, retryable: bool) -> None
```

### Function `recover_interrupted`

```python
recover_interrupted(*, workspace_id: str) -> int
```

Requeue work abandoned by a worker that released the exclusive lock.

### Function `renew`

```python
renew(claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None
```

Extend one still-owned fenced lease without changing its epoch.

### Function `supersede`

```python
supersede(claim: ClaimedJob, *, result_code: str = 'newer_revision') -> None
```

### Function `update_progress`

```python
update_progress(claim: ClaimedJob, *, items_total: int, items_completed: int, items_failed: int) -> None
```

Persist bounded monotonic progress under the active fenced lease.

## `contextunity.forge.jobs.repository_contract`

Path: `services/forge/src/contextunity/forge/jobs/repository_contract.py`

Shared schema, bounds, and validators for Forge maintenance jobs.

## `contextunity.forge.jobs.repository_storage`

Path: `services/forge/src/contextunity/forge/jobs/repository_storage.py`

SQLite lifecycle, migration, event, and retention ownership.

### Class `RepositoryStorageMixin`

```python
class RepositoryStorageMixin
```

## `contextunity.forge.jobs.repository_subscriptions`

Path: `services/forge/src/contextunity/forge/jobs/repository_subscriptions.py`

Bounded status, subscription, event, and cursor ownership.

### Class `RepositorySubscriptionsMixin`

```python
class RepositorySubscriptionsMixin
```

## `contextunity.forge.jobs.repository_subscriptions.RepositorySubscriptionsMixin`

Path: `services/forge/src/contextunity/forge/jobs/repository_subscriptions.py`

### Function `acknowledge`

```python
acknowledge(*, workspace_id: str, subscription_id: str, cursor: int) -> None
```

### Function `read_events`

```python
read_events(*, workspace_id: str, subscription_id: str, limit: int = 20) -> list[JobEvent]
```

### Function `status`

```python
status(*, workspace_id: str, job_id: str) -> JobStatus
```

### Function `subscribe`

```python
subscribe(*, workspace_id: str, job_id: str, consumer_key: str, ttl_seconds: float = 300.0) -> SubscriptionResult
```

### Function `subscription_cursor`

```python
subscription_cursor(*, workspace_id: str, subscription_id: str) -> int
```

## `contextunity.forge.jobs.runner`

Path: `services/forge/src/contextunity/forge/jobs/runner.py`

Single-consumer runner for registered Forge maintenance jobs.

### Function `run_forge_job_once`

```python
run_forge_job_once(repository: ForgeJobRepository, workspace_id: str, registry: ForgeJobRegistry, *, owner: str | None = None, active_guard: Callable[{'cls': 'ExprList', 'elements': []}, bool] | None = None, inactive_error_code: str = 'workspace_changed', inactive_retryable: bool = False) -> bool
```

Claim and execute one job, cancelling effects after lease/identity loss.

## `contextunity.forge.jobs.runtime`

Path: `services/forge/src/contextunity/forge/jobs/runtime.py`

Configured workspace binding for the Forge jobs repository.

### Function `open_job_repository`

```python
open_job_repository(workspace: LocalWorkspace | None = None) -> ForgeJobRepository
```

### Function `resolve_job_workspace`

```python
resolve_job_workspace() -> LocalWorkspace
```

## `contextunity.forge.jobs.worker`

Path: `services/forge/src/contextunity/forge/jobs/worker.py`

Canonical single-consumer runtime for Forge-local maintenance jobs.

### Function `run_worker`

```python
run_worker(*, once: bool, poll_seconds: float, active_guard: Callable[{'cls': 'ExprList', 'elements': []}, bool] | None = None, worker_contract: str | None = None) -> None
```

Drain Forge maintenance jobs under the canonical workspace-cache lock.

### Function `run_worker_once`

```python
run_worker_once(*, job_repository: ForgeJobRepository, job_workspace: LocalWorkspace, job_registry: ForgeJobRegistry, job_owner: str, active_guard: Callable[{'cls': 'ExprList', 'elements': []}, bool] | None = None) -> bool
```

Process one fairly selected Forge maintenance job.

## `contextunity.forge.jobs.worker_lock`

Path: `services/forge/src/contextunity/forge/jobs/worker_lock.py`

Canonical workspace-scoped operating-system lock for Forge maintenance workers.

### Class `ForgeWorkerLock`

```python
class ForgeWorkerLock
```

Wait for and hold one advisory process lock for a complete worker lifetime.

## `contextunity.forge.lab`

Path: `services/forge/src/contextunity/forge/lab/__init__.py`

ContextForge documentation indexing and bounded operator tooling.

## `contextunity.forge.lab.brain_client`

Path: `services/forge/src/contextunity/forge/lab/brain_client.py`

Shared BrainClient factory using the operator bearer.

### Class `OperatorBrainClient`

```python
class OperatorBrainClient
```

Brain SDK client that forwards an already verified operator bearer.

### Function `brain_client_from_operator_bearer`

```python
brain_client_from_operator_bearer(*, label: str = 'forge') -> BrainClient
```

Build BrainClient using CU_FORGE_BOOTSTRAP_BEARER / request bearer.

### Function `require_system_operator`

```python
require_system_operator(brain: BrainClient) -> None
```

Reject user-bound credentials for the shared documentation tenant.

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

### Class `ForgeBrainDataContractError`

```python
class ForgeBrainDataContractError
```

Brain reported a non-retryable persisted-cell contract fault.

### Class `ForgeBrainDataError`

```python
class ForgeBrainDataError
```

Indexed Brain documentation violates the bounded public projection.

### Class `ForgeBrainQueryError`

```python
class ForgeBrainQueryError
```

Brain documentation query failed without exposing upstream diagnostics.

### Class `ForgeBrainSearchError`

```python
class ForgeBrainSearchError
```

Brain documentation search failed without exposing upstream diagnostics.

### Class `ForgeLabCapacityError`

```python
class ForgeLabCapacityError
```

A bounded Forge Lab queue has reached its configured capacity.

### Class `ForgeLabConnectorError`

```python
class ForgeLabConnectorError
```

Brain connectivity failure from Forge Lab.

### Class `ForgeLabInvalidArgumentError`

```python
class ForgeLabInvalidArgumentError
```

A Forge Lab request violated its closed input contract.

## `contextunity.forge.lab.mcp`

Path: `services/forge/src/contextunity/forge/lab/mcp/__init__.py`

ContextForge lab MCP subpackage — tool registration.

## `contextunity.forge.lab.mcp.tools`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/__init__.py`

ContextForge lab MCP tools package.

## `contextunity.forge.lab.mcp.tools.cell_edges`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/cell_edges.py`

Read-only Forge MCP projection of canonical Brain CellEdge traversal.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register read-only CellEdge traversal for local and HTTP transports.

### Function `traverse_cell_graph`

```python
traverse_cell_graph(request: TraverseCellGraphInput) -> CellGraphTraversal
```

Traverse authorized CellEdge topology without Cell content.

## `contextunity.forge.lab.mcp.tools.doc_job_tools`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/doc_job_tools.py`

Bounded MCP metadata surface for durable documentation jobs.

### Class `DocJobStatusResponse`

```python
class DocJobStatusResponse
```

Sanitized public projection of durable documentation job state.

### Function `enqueue_doc_delete`

```python
enqueue_doc_delete(source_paths: Annotated[list[str], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_delete', 'name': 'Field'}, 'name': 'description', 'value': "'Exact deleted admissible Markdown source paths to remove.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_delete', 'name': 'Field'}}]) -> DocJobResult
```

Enqueue exact deleted admissible Markdown source cleanup without running a worker.

### Function `enqueue_doc_refresh`

```python
enqueue_doc_refresh(paths: Annotated[list[str] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}, 'name': 'description', 'value': "'Workspace-relative changed documentation paths to refresh.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}}] = None, deleted_source_paths: Annotated[list[str] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}, 'name': 'description', 'value': "'Exact deleted admissible Markdown source paths to clean up.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}}] = None, service: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}, 'name': 'description', 'value': "'Optional canonical service filter such as contextunity.forge; cannot be combined with explicit paths.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}}] = None, force: Annotated[bool, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}, 'name': 'description', 'value': "'Reprocess an unchanged revision; default false.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_refresh', 'name': 'Field'}}] = False) -> DocJobResult
```

Enqueue `_doc` refresh/cleanup metadata without reading source files.

### Function `enqueue_doc_rename`

```python
enqueue_doc_rename(from_source_path: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_rename', 'name': 'Field'}, 'name': 'description', 'value': "'Exact old indexed source path to remove first.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_rename', 'name': 'Field'}}], replacement_path: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_rename', 'name': 'Field'}, 'name': 'description', 'value': "'Workspace-relative replacement document path to refresh.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'enqueue_doc_rename', 'name': 'Field'}}]) -> DocJobResult
```

Enqueue ordered old-source cleanup plus one replacement-source refresh.

### Function `get_doc_job_status`

```python
get_doc_job_status(job_id: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc_job_status', 'name': 'Field'}, 'name': 'description', 'value': "'Durable job ID returned by an enqueue tool.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'get_doc_job_status', 'name': 'Field'}}]) -> DocJobStatusResponse
```

Read bounded job metadata with an allowlisted failure reason only.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register metadata-only documentation job tools.

## `contextunity.forge.lab.mcp.tools.docs`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py`

Documentation query tools over canonical BrainCells.

### Class `DocListItem`

```python
class DocListItem
```

### Class `DocSearchItem`

```python
class DocSearchItem
```

One bounded semantic documentation search result.

### Class `DocSearchResponse`

```python
class DocSearchResponse
```

Byte-bounded semantic search page.

### Class `DocStatsResult`

```python
class DocStatsResult
```

### Class `DocumentChunk`

```python
class DocumentChunk
```

One documentation chunk returned by the MCP read contract.

### Class `DocumentResponse`

```python
class DocumentResponse
```

Stable, non-recursive response for one documentation source.

### Function `doc_stats`

```python
doc_stats() -> DocStatsResult
```

Documentation index statistics.

### Function `get_doc`

```python
get_doc(source_path: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'max_length', 'value': '4096'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'description', 'value': "'Exact repository-relative source_path returned by search_docs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}}], limit: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'le', 'value': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'MAX_DOC_CHUNKS'}}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'description', 'value': "'Maximum chunks requested; default 32, maximum 64. The response byte budget may return fewer with next_offset.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_DOC_CHUNKS'}, offset: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'ge', 'value': '0'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'le', 'value': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'MAX_DOC_OFFSET'}}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}, 'name': 'description', 'value': "'Deterministic chunk offset for pagination; default 0.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'get_doc', 'name': 'Field'}}] = 0) -> DocumentResponse
```

Get intact chunks within a byte-bounded page; follow next_offset when truncated.

### Function `list_docs`

```python
list_docs(service: str | None = None, doc_type: str | None = None) -> list[DocListItem]
```

List indexed documents grouped by source path.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register documentation query tools on the MCP server.

### Function `search_docs`

```python
search_docs(query: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'min_length', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'max_length', 'value': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'MAX_DOC_SEARCH_QUERY_CHARS'}}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'description', 'value': "'Semantic documentation query, maximum 4096 characters.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}}], service: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'min_length', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'max_length', 'value': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'MAX_DOC_SERVICE_CHARS'}}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'description', 'value': "'Optional exact component filter, for example brain, forge, router, or worker.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}}] = None, doc_type: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'min_length', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'max_length', 'value': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'MAX_DOC_TYPE_CHARS'}}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'description', 'value': "'Optional exact documentation-type metadata filter.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}}] = None, limit: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'le', 'value': '100'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}, 'name': 'description', 'value': "'Maximum results; default 5.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'search_docs', 'name': 'Field'}}] = 5) -> DocSearchResponse
```

Return a byte-bounded semantic search page; use get_doc for full chunks.

## `contextunity.forge.lab.mcp.tools.docs_refresh`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/docs_refresh.py`

Thin adapter for documentation refresh application services.

## `contextunity.forge.lab.mcp.tools.docs_sources`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/docs_sources.py`

Compatibility adapter for documentation source application contracts.

## `contextunity.forge.lab.mcp.tools.docs_staleness`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/docs_staleness.py`

Documentation index staleness checks.

### Class `StaleDocResult`

```python
class StaleDocResult
```

### Function `check_index_staleness`

```python
check_index_staleness(brain: BrainClient, *, tenant: str, monorepo_path: Path, workspace_path: Path) -> list[StaleDocResult]
```

Compare indexed file hashes with sources bounded by the workspace root.

## `contextunity.forge.lab.mcp.tools.ingestion`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/ingestion.py`

CLI-owned helpers for bounded documentation ingestion and maintenance.

### Class `CleanupResult`

```python
class CleanupResult
```

### Class `DocSourceResult`

```python
class DocSourceResult
```

### Function `check_staleness`

```python
check_staleness() -> list[StaleDocResult]
```

Compare indexed docs with bounded filesystem sources.

### Function `cleanup_stale`

```python
cleanup_stale(dry_run: bool = True) -> CleanupResult
```

Report stale docs; reject deletion until Brain owns that contract.

### Function `discover_docs_for_refresh`

```python
discover_docs_for_refresh(service_filter: str | None = None, paths: list[str] | None = None) -> list[DiscoveredDoc]
```

Find Markdown under explicitly configured or requested workspace roots.

### Function `documentation_tenant`

```python
documentation_tenant() -> str
```

Return the exact production documentation tenant or fail closed.

### Function `list_doc_sources`

```python
list_doc_sources(paths: list[str] | None = None) -> list[DocSourceResult]
```

Preview bounded Markdown sources selected by explicit or configured roots.

### Function `open_brain_for_refresh`

```python
open_brain_for_refresh() -> AsyncGenerator[BrainClient]
```

Open a Brain client bound to the bearer of this MCP tool call.

## `contextunity.forge.lab.mcp.tools.workspace`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/workspace.py`

Thin stdio MCP adapters for Forge workspace intelligence services.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register checkout tools only on the dedicated stdio FastMCP instance.

## `contextunity.forge.mcp`

Path: `services/forge/src/contextunity/forge/mcp/__init__.py`

ContextForge mcp subpackage — unified FastMCP server (WS-2 + WS-3).

## `contextunity.forge.mcp.errors`

Path: `services/forge/src/contextunity/forge/mcp/errors.py`

Sanitized ContextUnity exception adaptation at the Forge MCP boundary.

### Class `ContextUnityMcpErrorMiddleware`

```python
class ContextUnityMcpErrorMiddleware
```

Preserve MCP failure semantics while exposing stable ContextUnity codes.

## `contextunity.forge.mcp.errors.ContextUnityMcpErrorMiddleware`

Path: `services/forge/src/contextunity/forge/mcp/errors.py`

### Function `on_call_tool`

```python
on_call_tool(context: MiddlewareContext, call_next: CallNext[, ToolResult]) -> ToolResult
```

## `contextunity.forge.mcp.server`

Path: `services/forge/src/contextunity/forge/mcp/server.py`

ContextForge MCP server for the Brain-backed ``_doc`` tenant.

### Function `create_local_mcp`

```python
create_local_mcp() -> FastMCP
```

Create the trusted stdio server from the resolved C0 local-evidence gate.

### Function `run`

```python
run(transport: str = 'stdio', *, port: int | None = None, host: str | None = None) -> None
```

Run the unified Forge MCP server.

## `contextunity.forge.mcp.write_contract`

Path: `services/forge/src/contextunity/forge/mcp/write_contract.py`

Fail-closed local-stdio MCP write-contract admission.

### Class `LocalMcpWriteContractContext`

```python
class LocalMcpWriteContractContext
```

Lease identity supplied explicitly to local in-process write workers.

### Class `McpWriteContractMismatchError`

```python
class McpWriteContractMismatchError
```

A local borrower may read but its write contract is not active.

### Class `McpWriteContractUnavailableError`

```python
class McpWriteContractUnavailableError
```

The local lease state cannot safely authorize a mutation.

### Function `require_inherited_local_mcp_write_contract`

```python
require_inherited_local_mcp_write_contract() -> str
```

Require a complete inherited worker contract and return its active fingerprint.

### Function `require_local_mcp_write_contract`

```python
require_local_mcp_write_contract(context: LocalMcpWriteContractContext | None = None) -> str | None
```

Authorize a local MCP mutation from explicit or inherited lease context.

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
count(*, tenant_id: str | None = None, status: str | None = None) -> int
```

Count agents matching optional filters.

### Function `delete`

```python
delete(agent_id: str) -> bool
```

Delete an agent by ID.

### Function `get`

```python
get(agent_id: str, *, tenant_id: str | None = None) -> AgentRecord | None
```

Retrieve an agent by ID, optionally constrained to one tenant.

### Function `list`

```python
list(*, tenant_id: str | None = None, status: str | None = None, limit: int = 200, offset: int = 0) -> list[AgentRecord]
```

List agents with optional filtering.

### Function `tenants`

```python
tenants(*, tenant_id: str | None = None) -> list[str]
```

Get distinct non-null tenant IDs, optionally constrained to one tenant.

### Function `upsert`

```python
upsert(record: AgentRecord) -> AgentRecord
```

Insert or update an agent record.

## `contextunity.forge.workspace.ast_search`

Path: `services/forge/src/contextunity/forge/workspace/ast_search.py`

Descriptor-snapshotted bounded ast-grep workspace search.

### Function `ast_grep_search`

```python
ast_grep_search(pattern: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'min_length', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'max_length', 'value': '4096'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Valid ast-grep code pattern using metavariables such as $X or $$$ARGS.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}], language: Annotated[Literal['javascript', 'python', 'typescript'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Parser language for the structural pattern.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}], paths: Annotated[list[str] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Up to 16 repository-relative files/directories; defaults to source roots.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}] = None, limit: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'le', 'value': '100'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Maximum returned matches; default 50.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}] = 50, timeout_seconds: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'le', 'value': '30'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Subprocess timeout in seconds; default 10.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}] = 10) -> AstGrepResult
```

Run bounded read-only ast-grep over allowlisted worktree source paths.

## `contextunity.forge.workspace.checkpoint_admission`

Path: `services/forge/src/contextunity/forge/workspace/checkpoint_admission.py`

Bounded selection and durable admission helpers for session checkpoints.

### Class `CheckpointSelection`

```python
class CheckpointSelection
```

### Class `DocumentationPlan`

```python
class DocumentationPlan
```

### Function `collect_checkpoint_selection`

```python
collect_checkpoint_selection(workspace: LocalWorkspace, *, expected: set[str], include_untracked: bool) -> CheckpointSelection
```

### Function `plan_checkpoint_documentation`

```python
plan_checkpoint_documentation(workspace: LocalWorkspace, *, changed: list[_ChangedPath], selected_paths: list[str]) -> DocumentationPlan
```

### Function `queue_checkpoint_code_map`

```python
queue_checkpoint_code_map(workspace: LocalWorkspace, *, selected_paths: list[str], refresh_code_map: Literal['auto', 'force', 'skip'], consumer_key: str) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]
```

### Function `queue_checkpoint_documentation`

```python
queue_checkpoint_documentation(workspace: LocalWorkspace, *, plan: DocumentationPlan, refresh_docs: Literal['auto', 'skip'], consumer_key: str) -> tuple[CheckpointDocumentation, list[CheckpointJob], list[str]]
```

### Function `validate_expected_paths`

```python
validate_expected_paths(expected_paths: list[str] | None) -> set[str]
```

## `contextunity.forge.workspace.checkpoint_service`

Path: `services/forge/src/contextunity/forge/workspace/checkpoint_service.py`

Session checkpoint orchestration over durable Forge maintenance jobs.

### Function `session_checkpoint`

```python
session_checkpoint(expected_paths: Annotated[list[str] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'max_length', 'value': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': '_MAX_CHECKPOINT_EXPECTED_PATHS'}}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Up to 256 changed paths to process; other changes are reported as unowned.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = None, refresh_code_map: Annotated[Literal['auto', 'force', 'skip'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Code Map refresh policy; default auto.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = 'auto', refresh_docs: Annotated[Literal['auto', 'skip'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Whether to enqueue changed documentation metadata.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = 'auto', include_untracked: Annotated[bool, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Include untracked files in the changed set; default true.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = True) -> SessionCheckpointReceipt
```

Refresh local index and changed Forge documentation once per Git changed set.

## `contextunity.forge.workspace.checkpoint_support`

Path: `services/forge/src/contextunity/forge/workspace/checkpoint_support.py`

Git parsing, fingerprints, receipts, and projection helpers for checkpoints.

## `contextunity.forge.workspace.code_map.index_builder`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_builder.py`

### Function `build`

```python
build(root: Path, database: Path | None = None, force: bool = False) -> JsonObject
```

### Function `counts`

```python
counts(connection) -> JsonObject
```

### Function `database_path`

```python
database_path(root: Path) -> Path
```

### Function `is_current`

```python
is_current(root: Path, database: Path) -> bool
```

Return whether a complete database matches the current source corpus.

## `contextunity.forge.workspace.code_map.index_extract`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_extract.py`

### Class `FunctionBody`

```python
class FunctionBody
```

### Class `FunctionFact`

```python
class FunctionFact
```

### Class `PythonCollector`

```python
class PythonCollector
```

### Class `PythonUnit`

```python
class PythonUnit
```

### Function `extract`

```python
extract(root: Path, paths: list[Path]) -> Facts
```

## `contextunity.forge.workspace.code_map.index_extract.FunctionBody`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_extract.py`

### Function `generic_visit`

```python
generic_visit(node) -> None
```

### Function `visit_AsyncFunctionDef`

```python
visit_AsyncFunctionDef(node) -> None
```

### Function `visit_ClassDef`

```python
visit_ClassDef(node) -> None
```

### Function `visit_FunctionDef`

```python
visit_FunctionDef(node) -> None
```

## `contextunity.forge.workspace.code_map.index_extract.PythonCollector`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_extract.py`

### Function `visit_AsyncFunctionDef`

```python
visit_AsyncFunctionDef(node) -> None
```

### Function `visit_ClassDef`

```python
visit_ClassDef(node) -> None
```

### Function `visit_FunctionDef`

```python
visit_FunctionDef(node) -> None
```

## `contextunity.forge.workspace.code_map.index_model`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_model.py`

### Class `Edge`

```python
class Edge
```

### Class `Facts`

```python
class Facts
```

### Class `Node`

```python
class Node
```

### Class `SourceInventory`

```python
class SourceInventory
```

Deterministic source paths plus bounded discovery-quality counters.

### Function `corpus_hash`

```python
corpus_hash(root: Path, paths: Iterable[Path]) -> str
```

### Function `discover_source_files`

```python
discover_source_files(root: Path) -> SourceInventory
```

Walk source roots once while pruning deterministic noise before descent.

### Function `index_version`

```python
index_version() -> str
```

### Function `insert_facts`

```python
insert_facts(connection, facts: Facts) -> None
```

### Function `metadata`

```python
metadata(connection, key: str) -> str | None
```

### Function `row_dict`

```python
row_dict(row) -> JsonObject
```

### Function `worktree_fingerprint`

```python
worktree_fingerprint(root: Path) -> str | None
```

Return a bounded Git/worktree fingerprint over the indexed source domain.

## `contextunity.forge.workspace.code_map.index_model.Facts`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_model.py`

### Function `edge`

```python
edge(edge: Edge) -> None
```

### Function `error`

```python
error(path: str, line: int, message: str) -> None
```

### Function `node`

```python
node(node: Node) -> None
```

## `contextunity.forge.workspace.code_map.index_python_links`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_python_links.py`

### Function `link_python`

```python
link_python(units: list[PythonUnit], functions: list[FunctionFact], module_ids: dict[str, str], facts: Facts) -> None
```

## `contextunity.forge.workspace.code_map.index_quality`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_quality.py`

Immutable Code Map quality snapshot computed inside an atomic rebuild.

### Function `quality_snapshot`

```python
quality_snapshot(connection, *, excluded_files: int, pruned_directories: int) -> JsonObject
```

Compute one complete quality snapshot for an immutable database generation.

## `contextunity.forge.workspace.code_map.index_queries`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_queries.py`

### Function `diff_impact`

```python
diff_impact(connection, changed_paths: list[str], *, depth: int = 2, limit: int = 80, profile: str = 'release') -> JsonObject
```

Aggregate existing file-selector impact projections for a bounded Git changed set.

### Function `doctor`

```python
doctor(connection, limit: int = 80) -> JsonObject
```

### Function `dump`

```python
dump(value: JsonObject) -> None
```

### Function `explain`

```python
explain(connection, selector: str, *, depth: int = 2, limit: int = 80, profile: str = 'runtime') -> JsonObject
```

Compose existing bounded graph primitives into one exact symbol explanation.

### Function `export_graph`

```python
export_graph(connection, output: Path) -> JsonObject
```

### Function `find_path`

```python
find_path(connection, start: str, end: str, max_depth: int = 8, limit: int = 80, profile: str = 'runtime') -> JsonObject
```

### Function `impact`

```python
impact(connection, selector: str, depth: int = 3, limit: int = {'cls': 'ExprName', 'member': None, 'name': 'MAX_GRAPH_NODES'}, view: str = 'full', profile: str = 'runtime') -> JsonObject
```

### Function `neighbors`

```python
neighbors(connection, selector: str, direction: str = 'both', depth: int = 1, limit: int = {'cls': 'ExprName', 'member': None, 'name': 'MAX_GRAPH_NODES'}) -> JsonObject
```

### Function `query`

```python
query(connection, term: str, with_rationale: bool = False, kind: str | None = None, limit: int = 80) -> JsonObject
```

Return one coherent, deterministically bounded term-centered subgraph.

### Function `resolve_selector`

```python
resolve_selector(connection, selector: str) -> list[str]
```

### Function `slice_evidence`

```python
slice_evidence(connection, selector: str, limit: int = 80) -> JsonObject
```

Return a bounded evidence slice for an RPC, file, module, or symbol.

### Function `slice_rpc`

```python
slice_rpc(connection, selector: str, limit: int = 80) -> JsonObject
```

Return one coherently bounded RPC evidence slice.

### Function `status`

```python
status(connection) -> JsonObject
```

### Function `unwired`

```python
unwired(connection, limit: int = 80) -> JsonObject
```

## `contextunity.forge.workspace.code_map.index_sources`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_sources.py`

### Function `component_names`

```python
component_names(root: Path, paths: list[Path], facts: Facts) -> dict[str, str]
```

### Function `component_root`

```python
component_root(relative: str) -> str
```

### Function `extract_proto`

```python
extract_proto(path: Path, relative: str, module_id: str, facts: Facts) -> None
```

### Function `extract_typescript`

```python
extract_typescript(path: Path, relative: str, module_id: str, component_id: str, path_modules: dict[str, str], facts: Facts) -> None
```

### Function `extract_yaml`

```python
extract_yaml(path: Path, relative: str, module_id: str, facts: Facts) -> None
```

### Function `is_generated_path`

```python
is_generated_path(relative: str) -> bool
```

### Function `is_test_path`

```python
is_test_path(relative: str) -> bool
```

### Function `link_proto_contracts`

```python
link_proto_contracts(facts: Facts) -> None
```

### Function `module_name`

```python
module_name(relative: str) -> str
```

## `contextunity.forge.workspace.code_map.index_types`

Path: `services/forge/src/contextunity/forge/workspace/code_map/index_types.py`

### Function `empty_json_object`

```python
empty_json_object() -> JsonObject
```

### Function `normalize_json`

```python
normalize_json(value: object) -> JsonValue
```

Validate an untyped decoder/SQLite value as JSON-compatible data.

### Function `parse_json_object`

```python
parse_json_object(raw: str) -> JsonObject
```

Decode one JSON object and reject scalar/array roots.

## `contextunity.forge.workspace.code_map.refresh_job`

Path: `services/forge/src/contextunity/forge/workspace/code_map/refresh_job.py`

Typed durable Code Map refresh job and exact-revision publication guard.

### Function `desired_code_map_revision`

```python
desired_code_map_revision(root: Path) -> str
```

Return the requested source+parser revision without a full scan on Git worktrees.

### Function `register_code_map_refresh_job`

```python
register_code_map_refresh_job(registry: ForgeJobRegistry, repository: ForgeJobRepository, workspace: LocalWorkspace) -> None
```

Register one workspace-bound Code Map handler in the supervisor registry.

## `contextunity.forge.workspace.code_map_operations`

Path: `services/forge/src/contextunity/forge/workspace/code_map_operations.py`

Validated dispatch for bounded Code Map read operations.

### Function `execute_query`

```python
execute_query(connection, workspace: LocalWorkspace, *, operation: str, selector: str | None, selector_to: str | None, depth: int, limit: int, direction: Literal['both', 'in', 'out'], view: Literal['full', 'paths-only', 'summary'], profile: CodeMapProfile, with_rationale: bool) -> JsonDict
```

Dispatch one validated operation against an open read connection.

### Function `require_selector`

```python
require_selector(operation: str, selector: str | None) -> str
```

Require a bounded selector only for operations that need one.

### Function `validate_query_parameters`

```python
validate_query_parameters(*, operation: str, selector: str | None, selector_to: str | None, depth: int | None, direction: str | None, view: str | None, profile: str | None, with_rationale: bool | None) -> None
```

Reject parameters that are not meaningful for the selected operation.

## `contextunity.forge.workspace.code_map_query`

Path: `services/forge/src/contextunity/forge/workspace/code_map_query.py`

Bounded Code Map read execution and stale-evidence projection.

### Class `EnqueueCodeMapRefresh`

```python
class EnqueueCodeMapRefresh
```

Write-owner callback injected by the public Code Map service.

### Function `query_code_map`

```python
query_code_map(workspace: LocalWorkspace, *, operation: Literal['diff-impact', 'doctor', 'explain', 'impact', 'neighbors', 'path', 'query', 'slice', 'unwired'], selector: str | None, selector_to: str | None, depth: int | None, limit: int, direction: Literal['both', 'in', 'out'] | None, view: Literal['full', 'paths-only', 'summary'] | None, profile: Literal['runtime', 'contract', 'security', 'config', 'tests', 'release'] | None, with_rationale: bool | None, refresh: Literal['auto', 'force', 'never'], enqueue_refresh: EnqueueCodeMapRefresh) -> CodeMapQueryResponse
```

Return the best bounded local graph evidence while refreshing out of band.

## `contextunity.forge.workspace.code_map_response`

Path: `services/forge/src/contextunity/forge/workspace/code_map_response.py`

Deterministic validation and byte budgeting for Code Map responses.

### Function `as_json_dict`

```python
as_json_dict(value: object) -> JsonDict
```

Narrow only JSON-compatible index data before returning it over MCP.

### Function `budget_code_map_result`

```python
budget_code_map_result(value: JsonDict, *, item_limit: int) -> JsonDict
```

Deterministically truncate list tails until the serialized response is bounded.

### Function `validate_result_bounds`

```python
validate_result_bounds(value: JsonValue, *, limit: int, _path: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> None
```

Fail closed when an operation violates its own bounded response contract.

## `contextunity.forge.workspace.code_map_service`

Path: `services/forge/src/contextunity/forge/workspace/code_map_service.py`

Durable Code Map request and bounded query ownership.

### Function `code_map_build`

```python
code_map_build(force: Annotated[bool, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_build', 'name': 'Field'}, 'name': 'description', 'value': "'Queue a unique rebuild even when the current revision is indexed.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_build', 'name': 'Field'}}] = False) -> CodeMapRefreshRequest
```

Durably enqueue a Code Map refresh without building on the request path.

### Function `code_map_query`

```python
code_map_query(operation: Annotated[Literal['diff-impact', 'doctor', 'explain', 'impact', 'neighbors', 'path', 'query', 'slice', 'unwired'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Closed graph operation to execute.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}], selector: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Node selector such as rpc:Service.Method, module:name, or file:path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, selector_to: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Destination selector; valid only for path queries.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, depth: Annotated[int | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'le', 'value': '8'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Traversal depth from 1 to 8.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, limit: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'le', 'value': '100'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Maximum coherent graph items; default 80.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = 80, direction: Annotated[Literal['both', 'in', 'out'] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Edge direction; accepted only for neighbors.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, view: Annotated[Literal['full', 'paths-only', 'summary'] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Impact response detail; accepted only for impact.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, profile: Annotated[Literal['runtime', 'contract', 'security', 'config', 'tests', 'release'] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Deterministic risk/ranking lens for diff-impact, explain, impact, or path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, with_rationale: Annotated[bool | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Add a MemPalace rationale-query hint; accepted only for query.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, refresh: Annotated[Literal['auto', 'force', 'never'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Reuse/rebuild policy. Stale auto/force returns status=pending with a durable job receipt; doctor+never returns a stale diagnostic.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = 'auto') -> CodeMapQueryResponse
```

Query the local Code Map through a closed operation contract.

## `contextunity.forge.workspace.constants`

Path: `services/forge/src/contextunity/forge/workspace/constants.py`

Fixed bounds for bounded Forge workspace operations.

## `contextunity.forge.workspace.contracts`

Path: `services/forge/src/contextunity/forge/workspace/contracts.py`

Strict public and internal models for Forge workspace tools.

### Class `AstGrepMatch`

```python
class AstGrepMatch
```

One bounded structural match under the trusted checkout.

### Class `AstGrepResult`

```python
class AstGrepResult
```

Structured local ast-grep result without shell execution.

### Class `CheckpointCodeMap`

```python
class CheckpointCodeMap
```

Code Map portion of a session checkpoint receipt.

### Class `CheckpointDocumentation`

```python
class CheckpointDocumentation
```

Documentation queue portion of a session checkpoint receipt.

### Class `CheckpointJob`

```python
class CheckpointJob
```

One durable job observed by a resumable checkpoint receipt.

### Class `CodeMapPendingResult`

```python
class CodeMapPendingResult
```

Durable Code Map refresh receipt returned without blocking the caller.

### Class `CodeMapQueryResult`

```python
class CodeMapQueryResult
```

One bounded Code Map query result.

### Class `CodeMapRefreshRequest`

```python
class CodeMapRefreshRequest
```

Durable metadata-only request for one Code Map refresh.

### Class `CodeMapStaleResult`

```python
class CodeMapStaleResult
```

Read-only result or diagnostic from a non-current local index.

### Class `SessionCheckpointReceipt`

```python
class SessionCheckpointReceipt
```

Idempotent summary of one local derived-surface checkpoint.

### Class `WorkspaceJobEvent`

```python
class WorkspaceJobEvent
```

### Class `WorkspaceJobEvents`

```python
class WorkspaceJobEvents
```

### Class `WorkspaceJobStatus`

```python
class WorkspaceJobStatus
```

Bounded public projection of one Forge maintenance job.

### Class `WorkspaceJobSubscription`

```python
class WorkspaceJobSubscription
```

## `contextunity.forge.workspace.exceptions`

Path: `services/forge/src/contextunity/forge/workspace/exceptions.py`

Typed, protocol-safe failures for Forge local evidence tools.

### Class `LocalEvidenceError`

```python
class LocalEvidenceError
```

Base local-evidence failure with stable MCP adaptation metadata.

### Class `LocalEvidenceInvalidArgumentError`

```python
class LocalEvidenceInvalidArgumentError
```

A bounded local-evidence request violated its public contract.

### Class `LocalEvidenceInvariantError`

```python
class LocalEvidenceInvariantError
```

Derived evidence violated an internal closed schema or path invariant.

### Class `LocalEvidenceStaleError`

```python
class LocalEvidenceStaleError
```

The disposable Code Map is absent or does not match the live corpus.

### Class `LocalEvidenceUnavailableError`

```python
class LocalEvidenceUnavailableError
```

A required local executable or bounded operation is temporarily unavailable.

## `contextunity.forge.workspace.identity`

Path: `services/forge/src/contextunity/forge/workspace/identity.py`

Trusted local-worktree resolution for Forge stdio evidence tools.

### Class `GitOutputLimitError`

```python
class GitOutputLimitError
```

Internal marker for a Git stream that exceeded its in-process byte budget.

### Class `LocalWorkspace`

```python
class LocalWorkspace
```

One launcher-owned, canonical ContextUnity worktree.

### Function `default_cache_root`

```python
default_cache_root() -> Path
```

Return the XDG cache parent for disposable local evidence databases.

### Function `normalize_relative_path`

```python
normalize_relative_path(raw: str, *, allow_secret_source_namespace: bool = False) -> str
```

Validate a worktree-relative path under the caller's evidence policy.

### Function `resolve_ast_path`

```python
resolve_ast_path(workspace: LocalWorkspace, raw: str) -> Path
```

Resolve one allowlisted AST search path and reject escapes/special files.

### Function `resolve_workspace`

```python
resolve_workspace(config: ForgeConfig, *, cache_root: Path | None = None) -> LocalWorkspace
```

Resolve and verify the one worktree allowed to local stdio tools.

### Function `run_git`

```python
run_git(root: Path, args: str = (), *, max_output_bytes: int = {'cls': 'ExprName', 'member': None, 'name': '_DEFAULT_GIT_OUTPUT_BYTES'}, timeout_seconds: float = {'cls': 'ExprName', 'member': None, 'name': '_GIT_TIMEOUT_SECONDS'}) -> bytes
```

Run a fixed read-only Git subcommand with config, time, and byte isolation.

### Function `workspace_instance_is_current`

```python
workspace_instance_is_current(workspace: LocalWorkspace) -> bool
```

Return false once the bound repository/worktree has been replaced.

### Function `workspace_lock`

```python
workspace_lock(workspace: LocalWorkspace) -> Generator[None]
```

Serialize publication of workspace-derived cache artifacts.

## `contextunity.forge.workspace.jobs_api`

Path: `services/forge/src/contextunity/forge/workspace/jobs_api.py`

Bounded public status and subscription operations for Forge workspace jobs.

### Function `acknowledge_workspace_job_events`

```python
acknowledge_workspace_job_events(subscription_id: str, cursor: int) -> None
```

### Function `get_workspace_job_status`

```python
get_workspace_job_status(job_id: str) -> WorkspaceJobStatus
```

### Function `read_workspace_job_events`

```python
read_workspace_job_events(subscription_id: str, limit: int = 20, wait_ms: int = 0) -> WorkspaceJobEvents
```

### Function `subscribe_workspace_job`

```python
subscribe_workspace_job(job_id: str, consumer_key: str, ttl_seconds: int = 300) -> WorkspaceJobSubscription
```

## `contextunity.forge.workspace.runtime`

Path: `services/forge/src/contextunity/forge/workspace/runtime.py`

Canonical Forge-configured workspace resolver shared by local tool owners.

## `contextunity.forge.workspace.service`

Path: `services/forge/src/contextunity/forge/workspace/service.py`

Compatibility facade for transport-independent Forge workspace services.

### Function `acknowledge_workspace_job_events`

```python
acknowledge_workspace_job_events(subscription_id: str, cursor: int) -> None
```

### Function `ast_grep_search`

```python
ast_grep_search(pattern: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'min_length', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'max_length', 'value': '4096'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Valid ast-grep code pattern using metavariables such as $X or $$$ARGS.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}], language: Annotated[Literal['javascript', 'python', 'typescript'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Parser language for the structural pattern.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}], paths: Annotated[list[str] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Up to 16 repository-relative files/directories; defaults to source roots.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}] = None, limit: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'le', 'value': '100'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Maximum returned matches; default 50.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}] = 50, timeout_seconds: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'le', 'value': '30'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}, 'name': 'description', 'value': "'Subprocess timeout in seconds; default 10.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'ast_grep_search', 'name': 'Field'}}] = 10) -> AstGrepResult
```

### Function `code_map_build`

```python
code_map_build(force: Annotated[bool, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_build', 'name': 'Field'}, 'name': 'description', 'value': "'Queue a unique rebuild even when the current revision is indexed.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_build', 'name': 'Field'}}] = False) -> CodeMapRefreshRequest
```

### Function `code_map_query`

```python
code_map_query(operation: Annotated[Literal['diff-impact', 'doctor', 'explain', 'impact', 'neighbors', 'path', 'query', 'slice', 'unwired'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Closed graph operation to execute.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}], selector: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Node selector such as rpc:Service.Method, module:name, or file:path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, selector_to: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Destination selector; valid only for path queries.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, depth: Annotated[int | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'le', 'value': '8'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Traversal depth from 1 to 8.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, limit: Annotated[int, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'ge', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'le', 'value': '100'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Maximum coherent graph items; default 80.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = 80, direction: Annotated[Literal['both', 'in', 'out'] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Edge direction; accepted only for neighbors.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, view: Annotated[Literal['full', 'paths-only', 'summary'] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Impact response detail; accepted only for impact.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, profile: Annotated[Literal['runtime', 'contract', 'security', 'config', 'tests', 'release'] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Deterministic risk/ranking lens for diff-impact, explain, impact, or path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, with_rationale: Annotated[bool | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Add a MemPalace rationale-query hint; accepted only for query.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = None, refresh: Annotated[Literal['auto', 'force', 'never'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}, 'name': 'description', 'value': "'Reuse/rebuild policy. Stale auto/force returns status=pending with a durable job receipt; doctor+never returns a stale diagnostic.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'code_map_query', 'name': 'Field'}}] = 'auto') -> CodeMapQueryResponse
```

### Function `get_workspace_job_status`

```python
get_workspace_job_status(job_id: str) -> WorkspaceJobStatus
```

### Function `read_workspace_job_events`

```python
read_workspace_job_events(subscription_id: str, limit: int = 20, wait_ms: int = 0) -> WorkspaceJobEvents
```

### Function `session_checkpoint`

```python
session_checkpoint(expected_paths: Annotated[list[str] | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'max_length', 'value': '256'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Up to 256 changed paths to process; other changes are reported as unowned.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = None, refresh_code_map: Annotated[Literal['auto', 'force', 'skip'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Code Map refresh policy; default auto.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = 'auto', refresh_docs: Annotated[Literal['auto', 'skip'], {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Whether to enqueue changed documentation metadata.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = 'auto', include_untracked: Annotated[bool, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}, 'name': 'description', 'value': "'Include untracked files in the changed set; default true.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprName', 'member': 'session_checkpoint', 'name': 'Field'}}] = True) -> SessionCheckpointReceipt
```

### Function `subscribe_workspace_job`

```python
subscribe_workspace_job(job_id: str, consumer_key: str, ttl_seconds: int = 300) -> WorkspaceJobSubscription
```

## `contextunity.forge.workspace.source_snapshot`

Path: `services/forge/src/contextunity/forge/workspace/source_snapshot.py`

Descriptor-bound bounded snapshots for checkout-backed workspace tools.

### Class `SourceSnapshot`

```python
class SourceSnapshot
```

One owner-only ephemeral tree containing descriptor-validated source bytes.

### Function `source_snapshot`

```python
source_snapshot(root: Path, relative_paths: Iterable[str], *, cache_dir: Path, max_files: int, max_file_bytes: int, max_total_bytes: int) -> Generator[SourceSnapshot]
```

Copy bounded regular files through one no-follow root capability.

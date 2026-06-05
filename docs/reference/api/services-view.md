# ContextView

Generated from Python AST and docstrings with Griffe.

Component: `services-view`
Package: `contextunity.view`
Code path: `services/view`
Role: Django operator UI and transitional Forge/View inspection surfaces.

Modules: `62`  
Public classes/functions/methods: `145`

## `contextunity.view`

Path: `services/view/src/contextunity/view/__init__.py`

ContextUnity Django app.

## `contextunity.view.admin`

Path: `services/view/src/contextunity/view/admin.py`

Django admin configuration for ContextUnity.

### Class `AgentAdmin`

```python
class AgentAdmin
```

Admin interface for Agent configuration.

## `contextunity.view.analytics`

Path: `services/view/src/contextunity/view/analytics/__init__.py`

Analytics modules.

## `contextunity.view.analytics.analytics_agent`

Path: `services/view/src/contextunity/view/analytics/analytics_agent.py`

Analytics Agent for System Analytics.

### Class `AnalyticsAgent`

```python
class AnalyticsAgent
```

Analytics agent for analyzing system metrics.

## `contextunity.view.analytics.analytics_agent.AnalyticsAgent`

Path: `services/view/src/contextunity/view/analytics/analytics_agent.py`

### Function `analyze_trends`

```python
analyze_trends(system_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'str'}, {'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'Any'}], 'implicit': True}], error_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'str'}, {'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'Any'}], 'implicit': True}], performance_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'str'}, {'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'Any'}], 'implicit': True}]) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'str'}, {'cls': 'ExprName', 'member': 'analyze_trends', 'name': 'Any'}], 'implicit': True}]
```

Analyzes operational trends from historical and current system metrics.

### Function `detect_anomalies`

```python
detect_anomalies(system_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'str'}, {'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'Any'}], 'implicit': True}], error_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'str'}, {'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'Any'}], 'implicit': True}], performance_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'str'}, {'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'Any'}], 'implicit': True}]) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'str'}, {'cls': 'ExprName', 'member': 'detect_anomalies', 'name': 'Any'}], 'implicit': True}]]
```

Identifies anomalies by comparing metric readings with baseline averages.

### Function `generate_insights`

```python
generate_insights(trends: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_insights', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_insights', 'name': 'Any'}], 'implicit': True}], anomalies: List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_insights', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_insights', 'name': 'Any'}], 'implicit': True}]]) -> List[str]
```

Synthesizes high-level insights from computed trends and active anomalies.

### Function `generate_report`

```python
generate_report(system_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_report', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_report', 'name': 'Any'}], 'implicit': True}], error_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_report', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_report', 'name': 'Any'}], 'implicit': True}], performance_analytics: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_report', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_report', 'name': 'Any'}], 'implicit': True}], trends: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_report', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_report', 'name': 'Any'}], 'implicit': True}], anomalies: List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_report', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_report', 'name': 'Any'}], 'implicit': True}]], insights: List[str]) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_report', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_report', 'name': 'Any'}], 'implicit': True}]
```

Aggregates metric diagnostics into a unified, comprehensive analysis report.

## `contextunity.view.analytics.error_detector`

Path: `services/view/src/contextunity/view/analytics/error_detector.py`

Error Detection for Self-Healing.

### Class `ErrorDetector`

```python
class ErrorDetector
```

Detects errors across ContextUnity services.

## `contextunity.view.analytics.error_detector.ErrorDetector`

Path: `services/view/src/contextunity/view/analytics/error_detector.py`

### Function `analyze_patterns`

```python
analyze_patterns(errors: List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'analyze_patterns', 'name': 'str'}, {'cls': 'ExprName', 'member': 'analyze_patterns', 'name': 'Any'}], 'implicit': True}]]) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'analyze_patterns', 'name': 'str'}, {'cls': 'ExprName', 'member': 'analyze_patterns', 'name': 'Any'}], 'implicit': True}]
```

Groups and counts error records by service, error type, and severity.

### Function `detect_all`

```python
detect_all() -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'detect_all', 'name': 'str'}, {'cls': 'ExprName', 'member': 'detect_all', 'name': 'Any'}], 'implicit': True}]]
```

Scans all registered services and logs to compile an active error inventory.

## `contextunity.view.api`

Path: `services/view/src/contextunity/view/api/__init__.py`

API clients.

## `contextunity.view.api.admin_client`

Path: `services/view/src/contextunity/view/api/admin_client.py`

Admin Client for ContextUnity Admin API.

### Class `AdminClient`

```python
class AdminClient
```

Client for ContextUnity Admin gRPC Service.

## `contextunity.view.api.admin_client.AdminClient`

Path: `services/view/src/contextunity/view/api/admin_client.py`

### Function `browse_memory`

```python
browse_memory(user_id: Optional[str] = None, tenant_id: Optional[str] = None, memory_type: str = 'episodic', hours: int = 24, limit: int = 50) -> ContextUnit
```

Browse memory contents for a user or agent.

### Function `check_service_connectivity`

```python
check_service_connectivity(service_endpoint: str) -> ContextUnit
```

Test connectivity to a service.

### Function `detect_errors`

```python
detect_errors() -> ContextUnit
```

Detect errors.

### Function `get_agent_activity`

```python
get_agent_activity(agent_id: str, hours: int = 24) -> ContextUnit
```

Get agent activity log.

### Function `get_agent_config`

```python
get_agent_config(agent_id: str) -> ContextUnit
```

Get agent configuration.

### Function `get_error_analytics`

```python
get_error_analytics(hours: int = 24) -> ContextUnit
```

Get error analytics.

### Function `get_healing_status`

```python
get_healing_status(service_endpoint: Optional[str] = None) -> ContextUnit
```

Get healing status.

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(layer: str, tenant_id: Optional[str] = None) -> ContextUnit
```

Get statistics for a specific memory layer.

### Function `get_memory_stats`

```python
get_memory_stats(tenant_id: Optional[str] = None) -> ContextUnit
```

Get statistics for all memory layers.

### Function `get_memory_usage`

```python
get_memory_usage(tenant_id: Optional[str] = None) -> ContextUnit
```

Get memory usage breakdown.

### Function `get_performance_analytics`

```python
get_performance_analytics(hours: int = 24) -> ContextUnit
```

Get performance analytics.

### Function `get_service_health`

```python
get_service_health() -> ContextUnit
```

Get health status of all services.

### Function `get_service_logs`

```python
get_service_logs(service_endpoint: str, lines: int = 100) -> ContextUnit
```

Get service logs.

### Function `get_service_metrics`

```python
get_service_metrics(service_endpoint: str) -> ContextUnit
```

Get detailed metrics for a service.

### Function `get_system_analytics`

```python
get_system_analytics(hours: int = 24) -> ContextUnit
```

Get system analytics.

### Function `get_trace_chain_of_thought`

```python
get_trace_chain_of_thought(trace_id: str) -> ContextUnit
```

Get trace chain of thought.

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> ContextUnit
```

Get trace details.

### Function `get_trace_langfuse`

```python
get_trace_langfuse(trace_id: str) -> ContextUnit
```

Get Langfuse cross-reference URL for a trace.

### Function `heal_service`

```python
heal_service(service_endpoint: str, error_type: Optional[str] = None) -> ContextUnit
```

Heal a service.

### Function `list_agents`

```python
list_agents(service: Optional[str] = None) -> ContextUnit
```

List all agents.

### Function `pause_agent`

```python
pause_agent(agent_id: str) -> ContextUnit
```

Pause an agent.

### Function `restart_agent`

```python
restart_agent(agent_id: str) -> ContextUnit
```

Restart an agent.

### Function `resume_agent`

```python
resume_agent(agent_id: str) -> ContextUnit
```

Resume an agent.

### Function `search_traces`

```python
search_traces(service: Optional[str] = None, agent_id: Optional[str] = None, status: Optional[str] = None, hours: int = 24) -> ContextUnit
```

Search traces.

### Function `update_agent_permissions`

```python
update_agent_permissions(agent_id: str, permissions: List[str]) -> ContextUnit
```

Update agent permissions.

## `contextunity.view.api.admin_token`

Path: `services/view/src/contextunity/view/api/admin_token.py`

View Service → Admin token factory.

### Function `get_view_admin_token`

```python
get_view_admin_token()
```

Return a cached ContextToken for contextunity.view → Admin/Brain calls.

## `contextunity.view.apps`

Path: `services/view/src/contextunity/view/apps.py`

Django app config for ContextUnity.

### Class `ContextviewConfig`

```python
class ContextviewConfig
```

App config for ContextUnity.

## `contextunity.view.apps.ContextviewConfig`

Path: `services/view/src/contextunity/view/apps.py`

### Function `ready`

```python
ready()
```

Initialize signing backend (dev server only).

## `contextunity.view.config`

Path: `services/view/src/contextunity/view/config.py`

contextunity.view service configuration.

### Class `ViewConfig`

```python
class ViewConfig
```

contextunity.view service configuration.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> ViewConfig
```

Load view config through the unified config loader.

## `contextunity.view.dashboard`

Path: `services/view/src/contextunity/view/dashboard/__init__.py`

Dashboard app for ContextUnity.

## `contextunity.view.dashboard.apps`

Path: `services/view/src/contextunity/view/dashboard/apps.py`

Dashboard app config.

### Class `DashboardConfig`

```python
class DashboardConfig
```

App config for Dashboard.

## `contextunity.view.dashboard.templatetags`

Path: `services/view/src/contextunity/view/dashboard/templatetags/__init__.py`

Custom Django templatetags for ContextView dashboard.

## `contextunity.view.dashboard.templatetags.brain_filters`

Path: `services/view/src/contextunity/view/dashboard/templatetags/brain_filters.py`

Custom template filters for Brain data display.

### Function `eq`

```python
eq(value, arg)
```

Safe comparison for templates where formatters remove spaces around ==.

### Function `format_ms`

```python
format_ms(value)
```

Format milliseconds as human-readable duration.

### Function `human_date`

```python
human_date(value)
```

Format ISO date as human-readable: '14 Feb 2026, 17:59:01.945'.

### Function `pprint_json`

```python
pprint_json(value)
```

Format dictionary or list as JSON string with indentation.

### Function `tool_count`

```python
tool_count(tool_calls)
```

Return the count of tool_calls (list or None).

### Function `truncate_id`

```python
truncate_id(value, length = 12)
```

Truncate a string (typically a UUID) to ``length`` chars + ellipsis.

## `contextunity.view.dashboard.urls`

Path: `services/view/src/contextunity/view/dashboard/urls.py`

Dashboard URLs.

## `contextunity.view.dashboard.views`

Path: `services/view/src/contextunity/view/dashboard/views/__init__.py`

Dashboard views.

## `contextunity.view.dashboard.views.agents`

Path: `services/view/src/contextunity/view/dashboard/views/agents.py`

Agent views — agent list and detail.

### Function `agent_detail`

```python
agent_detail(request, pk)
```

Agent detail view. Execution history from Brain traces.

### Function `agent_hierarchy`

```python
agent_hierarchy(request, trace_id: str | None = None)
```

Visualize agent hierarchy from trace data.

### Function `agents_list`

```python
agents_list(request)
```

List all agents with statistics.

## `contextunity.view.dashboard.views.charts`

Path: `services/view/src/contextunity/view/dashboard/views/charts.py`

Chart data API — JSON endpoint for ECharts.

### Function `chart_data`

```python
chart_data(request)
```

JSON endpoint: chart data for agents or services.

## `contextunity.view.dashboard.views.events`

Path: `services/view/src/contextunity/view/dashboard/views/events.py`

Event views — episodic events from Brain.

### Function `event_detail`

```python
event_detail(request, event_id)
```

Event detail. Reads from Brain episodic_events.

### Function `events_search`

```python
events_search(request)
```

Search episodic events from Brain.

## `contextunity.view.dashboard.views.index`

Path: `services/view/src/contextunity/view/dashboard/views/index.py`

Dashboard index — KPI overview with analytics.

### Function `index`

```python
index(request)
```

Dashboard overview page with rich analytics.

## `contextunity.view.dashboard.views.memory`

Path: `services/view/src/contextunity/view/dashboard/views/memory.py`

Memory statistics and events views.

### Function `memory_events`

```python
memory_events(request)
```

Memory events list.

### Function `memory_stats`

```python
memory_stats(request)
```

Memory statistics dashboard — episodes, knowledge nodes.

## `contextunity.view.dashboard.views.traces`

Path: `services/view/src/contextunity/view/dashboard/views/traces/__init__.py`

Traces views package.

## `contextunity.view.dashboard.views.traces.detail`

Path: `services/view/src/contextunity/view/dashboard/views/traces/detail.py`

Trace detail view.

### Function `trace_detail`

```python
trace_detail(request, trace_id)
```

Trace detail view with graph journey, cost estimation, and memory.

## `contextunity.view.dashboard.views.traces.search`

Path: `services/view/src/contextunity/view/dashboard/views/traces/search.py`

Trace search view.

### Function `traces_search`

```python
traces_search(request)
```

Search traces from Brain agent_traces table.

## `contextunity.view.data`

Path: `services/view/src/contextunity/view/data/__init__.py`

Data access layer for contextunity.view.

## `contextunity.view.data.aggregations`

Path: `services/view/src/contextunity/view/data/aggregations.py`

Aggregation utilities for Brain data.

### Function `aggregate_by_agent`

```python
aggregate_by_agent(executions: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aggregate_by_agent', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aggregate_by_agent', 'name': 'Any'}], 'implicit': True}]]) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aggregate_by_agent', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aggregate_by_agent', 'name': 'Any'}], 'implicit': True}]]
```

Aggregate executions by agent.

### Function `aggregate_by_service`

```python
aggregate_by_service(executions: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aggregate_by_service', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aggregate_by_service', 'name': 'Any'}], 'implicit': True}]]) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aggregate_by_service', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aggregate_by_service', 'name': 'Any'}], 'implicit': True}]]
```

Aggregate executions by service.

### Function `aggregate_executions`

```python
aggregate_executions(executions: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aggregate_executions', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aggregate_executions', 'name': 'Any'}], 'implicit': True}]]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aggregate_executions', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aggregate_executions', 'name': 'Any'}], 'implicit': True}]
```

Aggregate agent executions into totals.

## `contextunity.view.data.async_helpers`

Path: `services/view/src/contextunity/view/data/async_helpers.py`

Async helper — run BrainDataClient coroutines from sync Django views.

### Function `run_brain_async`

```python
run_brain_async(coro_factory: Callable[{'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'run_brain_async', 'name': 'Any'}], 'implicit': True}], args: Any = (), kwargs: Any = {}) -> Any
```

Run an async BrainDataClient call from a sync Django view.

## `contextunity.view.data.brain_client`

Path: `services/view/src/contextunity/view/data/brain_client.py`

BrainDataClient — Client for reading data from contextunity.brain via gRPC.

### Class `BrainDataClient`

```python
class BrainDataClient
```

Client for reading data from Brain via gRPC.

### Function `get_brain_client`

```python
get_brain_client() -> BrainDataClient
```

Factory: create BrainDataClient from resolved endpoints.

## `contextunity.view.data.brain_client.BrainDataClient`

Path: `services/view/src/contextunity/view/data/brain_client.py`

### Function `brain_search`

```python
brain_search(query: str, tenant_id: str = 'default', limit: int = 10) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'brain_search', 'name': 'str'}, {'cls': 'ExprName', 'member': 'brain_search', 'name': 'Any'}], 'implicit': True}]]
```

Semantic search across Brain knowledge.

### Function `close`

```python
close()
```

Close connections.

### Function `get_agent_executions`

```python
get_agent_executions(agent_id: Optional[str] = None, tenant_id: Optional[str] = None, hours: int = 24, limit: int = 100) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_agent_executions', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_agent_executions', 'name': 'Any'}], 'implicit': True}]]
```

Get agent executions from Brain traces.

### Function `get_episode_stats`

```python
get_episode_stats(tenant_id: str = 'default') -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_episode_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_episode_stats', 'name': 'Any'}], 'implicit': True}]
```

Get episode statistics from Brain.

### Function `get_episodic_events`

```python
get_episodic_events(user_id: Optional[str] = None, tenant_id: Optional[str] = None, limit: int = 100) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_episodic_events', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_episodic_events', 'name': 'Any'}], 'implicit': True}]]
```

Get episodic events from Brain (forwarding to get_recent_episodes).

### Function `get_recent_episodes`

```python
get_recent_episodes(tenant_id: str = 'default', user_id: str = '*', limit: int = 50) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_recent_episodes', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_recent_episodes', 'name': 'Any'}], 'implicit': True}]]
```

Get recent episodic events from Brain.

### Function `get_traces`

```python
get_traces(trace_id: Optional[str] = None, tenant_id: Optional[str] = None, service: Optional[str] = None, hours: int = 24, limit: int = 100) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_traces', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_traces', 'name': 'Any'}], 'implicit': True}]]
```

Get traces from Brain.

## `contextunity.view.data.brain_db`

Path: `services/view/src/contextunity/view/data/brain_db/__init__.py`

Direct Brain DB reader — reads from Brain's ``brain`` schema.

## `contextunity.view.data.brain_db.agents`

Path: `services/view/src/contextunity/view/data/brain_db/agents.py`

Agent discovery layer.

### Function `discover_agents_from_traces`

```python
discover_agents_from_traces() -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'discover_agents_from_traces', 'name': 'str'}, {'cls': 'ExprName', 'member': 'discover_agents_from_traces', 'name': 'Any'}], 'implicit': True}]]
```

Auto-discover unique agents from brain trace data.

### Function `sync_agents_from_traces`

```python
sync_agents_from_traces() -> int
```

Sync agents from Brain traces into Django Agent model.

## `contextunity.view.data.brain_db.analytics`

Path: `services/view/src/contextunity/view/data/brain_db/analytics.py`

Analytics and dashboard summary layer.

### Function `get_analytics_summary`

```python
get_analytics_summary() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_analytics_summary', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_analytics_summary', 'name': 'Any'}], 'implicit': True}]
```

Get rich analytics summary for the dashboard index.

## `contextunity.view.data.brain_db.episodes`

Path: `services/view/src/contextunity/view/data/brain_db/episodes.py`

Episodic events layer.

### Function `get_episode_by_id`

```python
get_episode_by_id(episode_id: str) -> EpisodeRow | None
```

Read a single episodic event by ID with full content.

### Function `get_episode_stats`

```python
get_episode_stats(tenant_id: str | None = None) -> EpisodeStats
```

Get episodic event statistics.

### Function `get_episodic_events`

```python
get_episodic_events(limit: int = 100, tenant_id: str | None = None, user_id: str | None = None) -> list[EpisodeRow]
```

Read episodic events from brain.episodic_events.

## `contextunity.view.data.brain_db.helpers`

Path: `services/view/src/contextunity/view/data/brain_db/helpers.py`

Helpers for direct DB reading from Brain schema.

### Function `get_db_cursor`

```python
get_db_cursor() -> Iterator[Any]
```

Get DB cursor from the 'brain' database alias.

### Function `is_sqlite`

```python
is_sqlite() -> bool
```

Check if the brain database backend is SQLite.

### Function `limit_clause`

```python
limit_clause(limit: int, params: list[Any]) -> str
```

Return a safe LIMIT clause, appending the value to *params*.

### Function `param_placeholder`

```python
param_placeholder() -> str
```

Return the parameter placeholder for the current backend.

### Function `table_name`

```python
table_name(name: str) -> str
```

Return the qualified table name — schema-prefixed for PG, plain for SQLite.

### Function `time_filter`

```python
time_filter(column: str, interval: str) -> str
```

Return a time-range filter clause for the current backend.

## `contextunity.view.data.brain_db.knowledge`

Path: `services/view/src/contextunity/view/data/brain_db/knowledge.py`

Knowledge nodes layer.

### Function `get_knowledge_node_by_id`

```python
get_knowledge_node_by_id(node_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_knowledge_node_by_id', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_knowledge_node_by_id', 'name': 'Any'}], 'implicit': True}] | None
```

Read a single knowledge node by ID with full content.

### Function `get_knowledge_nodes`

```python
get_knowledge_nodes(limit: int = 50, node_kind: str | None = None, tenant_id: str | None = None) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_knowledge_nodes', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_knowledge_nodes', 'name': 'Any'}], 'implicit': True}]]
```

Read knowledge nodes from brain.knowledge_nodes for display.

### Function `get_knowledge_stats`

```python
get_knowledge_stats(tenant_id: str | None = None) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_knowledge_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_knowledge_stats', 'name': 'Any'}], 'implicit': True}]
```

Get knowledge node statistics from brain.knowledge_nodes.

## `contextunity.view.data.brain_db.schemas`

Path: `services/view/src/contextunity/view/data/brain_db/schemas.py`

Centralized typed dicts describing the read models out of contextunity.brain.

### Class `AgentRow`

```python
class AgentRow
```

Represent and manage Agent Row logic within the system.

### Class `DbAnalyticsDict`

```python
class DbAnalyticsDict
```

Represent and manage Db Analytics Dict logic within the system.

### Class `EpisodeRow`

```python
class EpisodeRow
```

Represent and manage Episode Row logic within the system.

### Class `EpisodeStats`

```python
class EpisodeStats
```

Represent and manage Episode Stats logic within the system.

### Class `KnowledgeNode`

```python
class KnowledgeNode
```

Represent and manage Knowledge Node logic within the system.

### Class `KnowledgeStats`

```python
class KnowledgeStats
```

Represent and manage Knowledge Stats logic within the system.

### Class `TraceRow`

```python
class TraceRow
```

Represent and manage Trace Row logic within the system.

### Class `TraceStats`

```python
class TraceStats
```

Represent and manage Trace Stats logic within the system.

## `contextunity.view.data.brain_db.traces`

Path: `services/view/src/contextunity/view/data/brain_db/traces.py`

Trace reading layer.

### Function `estimate_trace_cost`

```python
estimate_trace_cost(trace: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'estimate_trace_cost', 'name': 'str'}, {'cls': 'ExprName', 'member': 'estimate_trace_cost', 'name': 'Any'}], 'implicit': True}]) -> float
```

Estimate USD cost for a single trace.

### Function `get_filter_options`

```python
get_filter_options() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_filter_options', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'get_filter_options', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'get_filter_options', 'name': 'str'}}], 'implicit': True}]
```

Get unique values for filter dropdowns (agent_ids, tenants, graphs).

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_related_episodes', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_related_episodes', 'name': 'Any'}], 'implicit': True}]]
```

Find episodic events linked to a trace by timestamp proximity.

### Function `get_session_traces`

```python
get_session_traces(session_id: str) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_session_traces', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_session_traces', 'name': 'Any'}], 'implicit': True}]]
```

Get all traces for a session (for session timeline).

### Function `get_trace_by_id`

```python
get_trace_by_id(trace_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_trace_by_id', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_trace_by_id', 'name': 'Any'}], 'implicit': True}] | None
```

Read a single trace by ID.

### Function `get_trace_stats`

```python
get_trace_stats() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_trace_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_trace_stats', 'name': 'Any'}], 'implicit': True}]
```

Get aggregate trace statistics.

### Function `get_traces`

```python
get_traces(limit: int = 100, tenant_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, time_range: str | None = None) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_traces', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_traces', 'name': 'Any'}], 'implicit': True}]]
```

Read agent traces from brain.agent_traces with rich filtering.

## `contextunity.view.data.multi_brain_client`

Path: `services/view/src/contextunity/view/data/multi_brain_client.py`

MultiBrainClient — Client for reading data from multiple Brain instances.

### Class `MultiBrainClient`

```python
class MultiBrainClient
```

Client for working with multiple Brain instances.

## `contextunity.view.data.multi_brain_client.MultiBrainClient`

Path: `services/view/src/contextunity/view/data/multi_brain_client.py`

### Function `get_agent_executions`

```python
get_agent_executions(brain_instance: Optional[str] = None, agent_id: Optional[str] = None, hours: int = 24, limit: int = 100) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_agent_executions', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_agent_executions', 'name': 'Any'}], 'implicit': True}]]
```

Get agent executions from Brain(s).

### Function `get_brain_endpoint`

```python
get_brain_endpoint(brain_instance: str) -> Optional[str]
```

Get endpoint for specific brain instance.

### Function `get_episodic_events`

```python
get_episodic_events(brain_instance: Optional[str] = None, tenant_id: Optional[str] = None, user_id: Optional[str] = None, limit: int = 100) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_episodic_events', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_episodic_events', 'name': 'Any'}], 'implicit': True}]]
```

Get episodic events from Brain(s).

### Function `get_traces`

```python
get_traces(brain_instance: Optional[str] = None, trace_id: Optional[str] = None, hours: int = 24, limit: int = 100) -> List[Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_traces', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_traces', 'name': 'Any'}], 'implicit': True}]]
```

Get traces from Brain(s).

### Function `list_brain_instances`

```python
list_brain_instances() -> List[str]
```

List available brain instance names.

## `contextunity.view.healing`

Path: `services/view/src/contextunity/view/healing/__init__.py`

Healing modules.

## `contextunity.view.healing.code_fixer`

Path: `services/view/src/contextunity/view/healing/code_fixer.py`

Code Fixer for Self-Healing.

### Class `CodeFixer`

```python
class CodeFixer
```

Automatically fixes code errors.

## `contextunity.view.healing.code_fixer.CodeFixer`

Path: `services/view/src/contextunity/view/healing/code_fixer.py`

### Function `fix_error`

```python
fix_error(error: str, file_path: str) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fix_error', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fix_error', 'name': 'Any'}], 'implicit': True}]
```

Fix a code error automatically.

## `contextunity.view.healing.service_healer`

Path: `services/view/src/contextunity/view/healing/service_healer.py`

Service Healing for Self-Healing.

### Class `ServiceHealer`

```python
class ServiceHealer
```

Attempts to heal services automatically.

## `contextunity.view.healing.service_healer.ServiceHealer`

Path: `services/view/src/contextunity/view/healing/service_healer.py`

### Function `heal`

```python
heal(service_endpoint: str, error_type: str | None = None) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'heal', 'name': 'str'}, {'cls': 'ExprName', 'member': 'heal', 'name': 'Any'}], 'implicit': True}]
```

Attempts to heal a service based on its current failure pattern.

### Function `restart_service`

```python
restart_service(service_endpoint: str) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'restart_service', 'name': 'str'}, {'cls': 'ExprName', 'member': 'restart_service', 'name': 'Any'}], 'implicit': True}]
```

Restarts a service daemon.

### Function `scale_service`

```python
scale_service(service_endpoint: str, replicas: str) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'scale_service', 'name': 'str'}, {'cls': 'ExprName', 'member': 'scale_service', 'name': 'Any'}], 'implicit': True}]
```

Scales a service's replica count.

## `contextunity.view.management.commands.seed_agents`

Path: `services/view/src/contextunity/view/management/commands/seed_agents.py`

Seed the Agent table with known ContextUnity ecosystem agents.

### Class `Command`

```python
class Command
```

Seed Agent table with known ContextUnity ecosystem agents.

## `contextunity.view.management.commands.seed_agents.Command`

Path: `services/view/src/contextunity/view/management/commands/seed_agents.py`

### Function `add_arguments`

```python
add_arguments(parser)
```

Define command arguments.

### Function `handle`

```python
handle(args = (), options = {})
```

Execute the seed command.

## `contextunity.view.mcp`

Path: `services/view/src/contextunity/view/mcp/__init__.py`

ContextUnity Admin MCP Server.

## `contextunity.view.mcp.server`

Path: `services/view/src/contextunity/view/mcp/server.py`

contextunity.view MCP Server — Brain-backed admin tools.

### Class `SearchResult`

```python
class SearchResult
```

Represent and manage Search Result logic within the system.

### Function `brain_search`

```python
brain_search(query: str, tenant_id: str = 'default', limit: int = 5) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'brain_search', 'name': 'str'}, {'cls': 'ExprName', 'member': 'brain_search', 'name': 'Any'}], 'implicit': True}]]
```

Semantic search across Brain knowledge.

### Function `get_agent_detail`

```python
get_agent_detail(agent_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_agent_detail', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_agent_detail', 'name': 'Any'}], 'implicit': True}]
```

Get agent details from Django DB.

### Function `get_episode_stats`

```python
get_episode_stats(tenant_id: str = 'default') -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_episode_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_episode_stats', 'name': 'Any'}], 'implicit': True}]
```

Get episodic memory statistics.

### Function `get_recent_episodes`

```python
get_recent_episodes(tenant_id: str = 'default', user_id: str = '*', limit: int = 10) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_recent_episodes', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_recent_episodes', 'name': 'Any'}], 'implicit': True}]]
```

Get recent episodes from Brain's episodic memory.

### Function `get_recent_traces`

```python
get_recent_traces(tenant_id: str = 'default', agent_id: str | None = None, limit: int = 20) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_recent_traces', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_recent_traces', 'name': 'Any'}], 'implicit': True}]]
```

Get recent execution traces from Brain.

### Function `get_trace_stats`

```python
get_trace_stats(tenant_id: str = 'default') -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_trace_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_trace_stats', 'name': 'Any'}], 'implicit': True}]
```

Get trace statistics — total count, agent breakdown.

### Function `list_agents`

```python
list_agents() -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'list_agents', 'name': 'str'}, {'cls': 'ExprName', 'member': 'list_agents', 'name': 'Any'}], 'implicit': True}]]
```

List registered agents from Django DB.

### Function `start_mcp_background`

```python
start_mcp_background()
```

Start MCP server in a background thread (streamable HTTP).

## `contextunity.view.models`

Path: `services/view/src/contextunity/view/models.py`

ContextUnity — Core models for agents configuration.

### Class `Agent`

```python
class Agent
```

Registered AI agent configuration in ContextUnity ecosystem.

## `contextunity.view.models.Agent`

Path: `services/view/src/contextunity/view/models.py`

### Class `AgentStatus`

```python
class AgentStatus
```

Status choices for an agent.

### Class `Meta`

```python
class Meta
```

Meta options for the Agent model.

## `contextunity.view.service`

Path: `services/view/src/contextunity/view/service/__init__.py`

ContextUnity Admin Service.

## `contextunity.view.service.admin_service`

Path: `services/view/src/contextunity/view/service/admin_service.py`

Admin gRPC Service for ContextUnity.

### Class `AdminService`

```python
class AdminService
```

gRPC service for ContextUnity administration and monitoring.

## `contextunity.view.service.admin_service.AdminService`

Path: `services/view/src/contextunity/view/service/admin_service.py`

### Function `BrowseMemory`

```python
BrowseMemory(request, context)
```

Browse memory contents for a user/session.

### Function `GetAgentActivity`

```python
GetAgentActivity(request, context)
```

Get activity log for an agent.

### Function `GetAgentConfig`

```python
GetAgentConfig(request, context)
```

Get configuration for a specific agent.

### Function `GetMemoryStats`

```python
GetMemoryStats(request, context)
```

Get statistics for all memory layers.

### Function `GetServiceHealth`

```python
GetServiceHealth(request, context)
```

Get health status of all services.

### Function `GetTraceDetails`

```python
GetTraceDetails(request, context)
```

Get full trace details for a given trace_id.

### Function `GetTraceLangfuse`

```python
GetTraceLangfuse(request, context)
```

Get Langfuse cross-reference URL for a trace.

### Function `ListAgents`

```python
ListAgents(request, context)
```

List all registered agents with their permissions.

### Function `SearchTraces`

```python
SearchTraces(request, context)
```

Search traces by criteria.

### Function `UpdateAgentPermissions`

```python
UpdateAgentPermissions(request, context)
```

Update permissions for an agent.

### Function `UpdateAgentTools`

```python
UpdateAgentTools(request, context)
```

Update allowed/denied tools for an agent.

## `contextunity.view.service.exceptions`

Path: `services/view/src/contextunity/view/service/exceptions.py`

Exception hierarchy for contextunity.view.

### Class `ContextviewError`

```python
class ContextviewError
```

Base exception for contextunity.view.

### Class `ViewNotFoundError`

```python
class ViewNotFoundError
```

Requested resource not found.

### Class `ViewValidationError`

```python
class ViewValidationError
```

Input or data validation failed.

## `contextunity.view.service.interceptors`

Path: `services/view/src/contextunity/view/service/interceptors.py`

gRPC interceptor for contextunity.view admin permission enforcement.

### Class `ViewPermissionInterceptor`

```python
class ViewPermissionInterceptor
```

View/Admin-specific permission interceptor.

## `contextunity.view.service.server`

Path: `services/view/src/contextunity/view/service/server.py`

gRPC Server for ContextUnity Admin Service.

### Function `serve`

```python
serve()
```

Start the Admin gRPC server.

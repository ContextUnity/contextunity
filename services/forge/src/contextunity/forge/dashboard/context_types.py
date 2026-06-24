"""Typed dashboard page contexts (builders → specs/routes)."""

from __future__ import annotations

from typing import NotRequired, TypedDict

from contextunity.core.types import JsonDict

from contextunity.forge.store.agents import AgentRecord

__all__ = [
    "AgentDetailContext",
    "AgentHierarchyContext",
    "AgentStats",
    "AgentsListContext",
    "ChartDataPayload",
    "EventDetailContext",
    "EventsSearchContext",
    "ExecutionRow",
    "IndexContext",
    "MemoryEventsContext",
    "MemoryStatsContext",
    "TraceDetailContext",
    "TracesSearchContext",
]


class AgentStats(TypedDict):
    total: int
    completed: int
    failed: int
    total_tokens: int
    avg_duration_ms: int


class ExecutionRow(TypedDict, total=False):
    id: str
    status: str
    created_at: object
    trace_id: str


class IndexContext(TypedDict):
    title: str
    active_nav: str
    is_local_mode: bool
    total_agents: int
    active_agents: int
    total_traces: int
    traces_24h: int
    traces_1h: int
    total_episodes: int
    total_knowledge_nodes: int
    tokens_24h_total: int
    total_tokens: int
    avg_timing_ms: int
    p95_timing_ms: int
    total_cost: str
    cost_24h_total: str
    unique_sessions: int
    unique_users: int
    security_event_count: int
    traces_per_hour_json: str
    trace_by_agent: JsonDict
    tool_usage: JsonDict
    knowledge_by_kind: JsonDict
    services_state: JsonDict
    trace_by_graph: JsonDict


class AgentsListContext(TypedDict):
    active_nav: str
    agents: list[AgentRecord]
    tenants: list[str]
    tenant_filter: str
    status_filter: str


class AgentDetailContext(TypedDict):
    active_nav: str
    agent_id: int
    agent: AgentRecord | None
    executions: list[ExecutionRow]
    stats: AgentStats


class AgentHierarchyContext(TypedDict):
    active_nav: str
    trace_id: str | None
    total_events: int
    hierarchy: JsonDict
    hierarchy_json: str


class TracesSearchContext(TypedDict):
    active_nav: str
    traces: list[JsonDict]
    total_traces: int
    agent_ids: list[str]
    agent_id: str
    tenant_ids: list[str]
    tenant_id: str
    graph_names: list[str]
    graph_name: str
    user_ids: list[str]
    user_id: str
    session_id: str
    service: str
    time_range: str
    error_message: NotRequired[str]


class TraceDetailContext(TypedDict):
    active_nav: str
    trace_id: str
    trace: JsonDict | None
    cost_usd: float
    session_traces: list[JsonDict]
    journey_steps: list[JsonDict]
    related_episodes: list[JsonDict]
    related_knowledge: list[JsonDict]
    redis_state: JsonDict
    langfuse_url: str
    graph_info_json: str
    messages_flow_json: str


class EventsSearchContext(TypedDict):
    active_nav: str
    event_type: str
    agent_id: str
    trace_id: str
    session_id: str
    tenant_id: str
    search_query: str
    time_range: str
    agent_events: list[JsonDict]
    memory_events: list[JsonDict]
    total_events: int


class EventDetailContext(TypedDict):
    active_nav: str
    event_id: str
    event: JsonDict | None


class MemoryStatsContext(TypedDict):
    active_nav: str
    tenant_id: str
    layer: str
    time_range: str
    layer_stats: JsonDict
    knowledge_nodes: list[JsonDict]
    knowledge_stats: JsonDict
    recent_events: list[JsonDict]


class MemoryEventsContext(TypedDict):
    active_nav: str
    events: list[JsonDict]
    tenant_id: str
    data_type: str
    subagent_id: str


class ChartDataPayload(TypedDict):
    labels: list[str]
    completed: list[int]
    failed: list[int]
    running: list[int]

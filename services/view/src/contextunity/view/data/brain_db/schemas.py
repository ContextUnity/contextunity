"""Centralized typed dicts describing the read models out of contextunity.brain."""

from __future__ import annotations

from typing import Any, NotRequired, TypedDict

from contextunity.core.types import JsonDict


class TraceRow(TypedDict):
    """Represent and manage Trace Row logic within the system."""

    error: NotRequired[str]
    id: str
    tenant_id: str
    agent_id: str
    session_id: str
    user_id: str
    graph_name: str
    tool_calls: NotRequired[list[dict[str, Any]]]
    token_usage: NotRequired[dict[str, Any]]
    timing_ms: int
    created_at: str
    metadata: NotRequired[dict[str, Any]]
    provenance: NotRequired[list[str]]
    auth_subject: NotRequired[str]
    client_ip: NotRequired[str]


class TraceStats(TypedDict):
    """Represent and manage Trace Stats logic within the system."""

    error: NotRequired[str]
    total_traces: int
    agents: dict[str, int]
    avg_latency_ms: float
    total_cost: float


class EpisodeRow(TypedDict):
    """Represent and manage Episode Row logic within the system."""

    error: NotRequired[str]
    id: str
    tenant_id: str
    user_id: NotRequired[str]
    session_id: str
    context_type: str
    content: str
    metadata: NotRequired[JsonDict]
    created_at: str
    auth_subject: NotRequired[str]
    client_ip: NotRequired[str]


class EpisodeStats(TypedDict):
    """Represent and manage Episode Stats logic within the system."""

    error: NotRequired[str]
    total_episodes: int
    oldest: str | None
    newest: str | None


class KnowledgeNode(TypedDict):
    """Represent and manage Knowledge Node logic within the system."""

    error: NotRequired[str]
    id: str
    tenant_id: str
    content: str
    attributes: NotRequired[dict[str, Any]]
    created_at: str
    updated_at: str


class KnowledgeStats(TypedDict):
    """Represent and manage Knowledge Stats logic within the system."""

    error: NotRequired[str]
    total_nodes: int
    tenants: dict[str, int]


class AgentRow(TypedDict):
    """Represent and manage Agent Row logic within the system."""

    error: NotRequired[str]
    agent_id: str
    name: str
    description: NotRequired[str]
    ownerUserId: NotRequired[str]
    ownerTenantId: NotRequired[str]
    isActive: bool
    isDeleted: bool
    version: NotRequired[str]
    capabilities: NotRequired[list[str]]
    metadata: NotRequired[dict[str, Any]]
    createdAt: str
    updatedAt: str
    deletedAt: NotRequired[str]


class DbAnalyticsDict(TypedDict):
    """Represent and manage Db Analytics Dict logic within the system."""

    error: NotRequired[str]
    traces: TraceStats
    episodes: EpisodeStats
    knowledge: dict[str, Any]
    storage: dict[str, int]

"""Core data models for ContextUnit SDK.

These are Pydantic models used for SDK operations.
"""

from __future__ import annotations

from datetime import UTC, datetime

from contextunity.core.types import (
    JsonDict,
    ScopeMatch,
    ScopePolicyCapability,
    ScopePolicyDecision,
    ScopePolicyFailureDecision,
)
from pydantic import BaseModel, ConfigDict, Field


class CotStep(BaseModel):
    """Chain of Thought step for agent reasoning."""

    agent: str
    action: str
    status: str = "pending"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CellSearchResult(BaseModel):
    """Canonical ranked BrainCell semantic/hybrid search result."""

    id: str
    tenant_id: str
    cell_kind: str
    content: str
    score: float = Field(ge=0.0)
    vector_score: float | None = None
    text_score: float | None = None
    source_type: str
    source_ref: str | None = None
    scope_path: str | None = None
    scope_policy_decision: ScopePolicyDecision = "gate_off_legacy"
    scope_policy_max_depth: int | None = Field(default=None, ge=0, le=64)
    content_hash: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visibility: str = "tenant"
    metadata: JsonDict = Field(default_factory=dict)


class CellSearchResultSet(BaseModel):
    """Bounded canonical search batch including Brain-owned policy evidence."""

    model_config = ConfigDict(frozen=True)

    values: tuple[CellSearchResult, ...] = ()
    scope_policy_decision: ScopePolicyDecision = "gate_off_legacy"
    scope_policy_max_depth: int | None = Field(default=None, ge=0, le=64)


class UnitMetrics(BaseModel):
    """Metrics for tracking unit processing costs and performance."""

    latency_ms: int = 0
    cost_usd: float = 0.0
    tokens_used: int = 0
    cost_limit_usd: float = 0.0

    # Observability — set by Router / client for deeper traceability
    network_ms: int = 0  # gRPC round-trip latency (measured by caller)
    wall_ms: int = 0  # Router-side wall-clock execution time


class SecurityScopes(BaseModel):
    """Capability-based access control scopes."""

    read: list[str] = Field(default_factory=list)
    write: list[str] = Field(default_factory=list)


__all__ = [
    "CellSearchResult",
    "CellSearchResultSet",
    "CotStep",
    "ScopeMatch",
    "ScopePolicyCapability",
    "ScopePolicyDecision",
    "ScopePolicyFailureDecision",
    "SecurityScopes",
    "UnitMetrics",
]

"""Core data models for ContextUnit SDK.

These are Pydantic models used for SDK operations.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class CotStep(BaseModel):
    """Chain of Thought step for agent reasoning."""

    agent: str
    action: str
    status: str = "pending"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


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
    "CotStep",
    "SecurityScopes",
    "UnitMetrics",
]

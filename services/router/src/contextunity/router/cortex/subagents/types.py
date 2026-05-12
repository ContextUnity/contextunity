"""Type definitions for sub-agents."""

from __future__ import annotations

import uuid
from typing import TypedDict


class SpawnTask(TypedDict, total=False):
    """Task descriptor passed to sub-agent spawning."""

    description: str
    context: str | dict[str, object]


class KnowledgeChunk(TypedDict):
    """Knowledge extracted from Brain."""

    content: str
    metadata: dict[str, object]
    score: float


class SubAgentConfig(TypedDict, total=False):
    """Agent configuration dictionary."""

    system_prompt: str
    max_iterations: int
    allowed_tools: list[str]
    denied_tools: list[str]
    strategy: str


class SubAgentResult(TypedDict, total=False):
    """Result from a single sub-agent execution."""

    subagent_id: str
    status: str
    result: dict[str, object]


class OrchestrationResult(TypedDict, total=False):
    """Aggregated results from multiple sub-agents."""

    total: int
    results: list[SubAgentResult]
    successful: list[SubAgentResult]
    failed: list[SubAgentResult]


class IsolationContext:
    """Isolation context for sub-agents."""

    def __init__(
        self,
        tenant_id: str | None = None,
        session_id: str | None = None,
        trace_id: str | None = None,
        parent_agent_id: str = "",
        subagent_id: str = "",
    ):
        self.tenant_id = tenant_id
        self.session_id = session_id
        self.trace_id = trace_id or self._generate_trace_id()
        self.parent_agent_id = parent_agent_id
        self.subagent_id = subagent_id

    @staticmethod
    def _generate_trace_id() -> str:
        """Generate a unique trace ID."""
        return uuid.uuid4().hex

    def to_dict(self) -> dict[str, str | None]:
        """Convert to dictionary."""
        return {
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "trace_id": self.trace_id,
            "parent_agent_id": self.parent_agent_id,
            "subagent_id": self.subagent_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, str | None]) -> IsolationContext:
        """Create from dictionary."""
        return cls(
            tenant_id=data.get("tenant_id"),
            session_id=data.get("session_id"),
            trace_id=data.get("trace_id"),
            parent_agent_id=data.get("parent_agent_id") or "",
            subagent_id=data.get("subagent_id") or "",
        )

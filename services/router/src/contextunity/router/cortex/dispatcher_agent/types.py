"""Dispatcher agent graph state types.

Contains only the dispatcher-specific graph state TypedDict.
Shared types (ExecutionMetadata, SecurityFlag, etc.) live in ``cortex/types.py``.
"""

from __future__ import annotations

from collections.abc import Sequence

from contextunity.core import ContextToken
from langchain_core.messages import BaseMessage

from ..types import (
    ExecutionMetadata,
    GraphState,
    SecurityFlag,
)


class DispatcherState(GraphState):
    """Full dispatcher state — all fields required.

    Extends ``GraphState`` with dispatcher-specific fields.
    ``state["field"]`` access is safe without ``.get()``.

    Always constructed with all keys populated in ``DispatcherService.invoke``
    and ``DispatcherService.stream``.

    Flow: agent -> security -> [execute|blocked|end]
                             -> execute -> tools -> agent
                             -> blocked -> agent (with error)
                             -> end -> reflect -> END
    """

    security_flags: list[SecurityFlag]
    hitl_approved: bool
    error_detected: bool
    healing_triggered: bool


def make_dispatcher_state(
    *,
    messages: Sequence[BaseMessage],
    access_token: ContextToken,
    tenant_id: str,
    session_id: str,
    platform: str,
    trace_id: str,
    max_iterations: int,
    allowed_tools: list[str],
    denied_tools: list[str],
    metadata: ExecutionMetadata | None = None,
) -> DispatcherState:
    """Create a fully initialized ``DispatcherState`` with zero-value defaults.

    Encapsulates the construction contract so callers never need to remember
    which fields require explicit initialization versus which can be zeroed.

    Args:
        messages: Initial conversation messages (typically a single ``HumanMessage``).
        access_token: The authenticated ``ContextToken`` for permission checks.
        tenant_id: Tenant isolation boundary (e.g. ``"acme-corp"``).
        session_id: Unique session identifier for checkpoint scoping.
        platform: Platform origin label (e.g. ``"telegram"``, ``"web"``).
        trace_id: Distributed tracing correlation ID.
        max_iterations: Hard limit on agent reasoning loops.
        allowed_tools: Whitelist of tool names the agent may invoke
            (``["*"]`` permits all).
        denied_tools: Blacklist of tool names the agent must not invoke.
        metadata: Optional execution metadata (user ID, graph name, etc.).

    Returns:
        A ``DispatcherState`` with all required keys populated, including
        zeroed counters (``iteration=0``), empty collections, and
        ``False`` flags for error/healing state.
    """
    return DispatcherState(
        messages=list(messages),
        access_token=access_token,
        tenant_id=tenant_id,
        session_id=session_id,
        platform=platform,
        trace_id=trace_id,
        metadata=metadata or ExecutionMetadata(),
        max_iterations=max_iterations,
        allowed_tools=allowed_tools,
        denied_tools=denied_tools,
        # — zero-value defaults —
        iteration=0,
        _start_ts=0.0,
        final_output={},
        structured_output="",
        intermediate_results={},
        _last_node="",
        _raw_output="",
        dynamic={},
        security_flags=[],
        hitl_approved=False,
        error_detected=False,
        healing_triggered=False,
    )


__all__ = [
    "DispatcherState",
    "make_dispatcher_state",
]

"""Brain Trace Tools for Router graphs.

Provides execution trace logging backed by ContextBrain via SDK.
Any graph (dispatcher, sql_analytics, etc.) can call this tool
in its final node to persist the execution trace for ContextView.

Uses the same BrainClient singleton as brain_memory_tools.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import tool

from contextrouter.modules.tools import register_tool

logger = logging.getLogger(__name__)

# Reuse the same BrainClient singleton
_brain_client = None


def _get_brain_client():
    """Get or create BrainClient singleton."""
    global _brain_client
    if _brain_client is None:
        from contextcore.permissions import Permissions
        from contextcore.sdk import BrainClient
        from contextcore.tokens import ContextToken

        from contextrouter.core import get_core_config

        brain_host = get_core_config().brain.grpc_endpoint
        token = ContextToken(
            token_id="router-trace-service",
            permissions=(
                Permissions.TRACE_WRITE,
                Permissions.TRACE_READ,
                Permissions.MEMORY_WRITE,
                Permissions.MEMORY_READ,
            ),
        )
        _brain_client = BrainClient(host=brain_host, mode="grpc", token=token)
    return _brain_client


# ============================================================================
# Tool: log_execution_trace
# ============================================================================


@tool
async def log_execution_trace(
    tenant_id: str,
    agent_id: str,
    session_id: str,
    user_id: str,
    graph_name: str,
    tool_calls: list[dict[str, Any]],
    token_usage: dict[str, int],
    timing_ms: int,
    metadata: dict[str, Any] | None = None,
    provenance: list[str] | None = None,
    security_flags: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Log a full execution trace to ContextBrain for observability.

    Call this at the end of any graph execution to persist the trace.
    The trace will be visible in ContextView dashboard.

    Args:
        tenant_id: Tenant identifier for isolation.
        agent_id: Agent/graph identifier (e.g. "contextmed:chat").
        session_id: Session identifier for grouping traces.
        user_id: User identifier.
        graph_name: Name of the graph that was executed.
        tool_calls: List of tool call summaries (tool name, status, timing).
        token_usage: Total token usage dict (input_tokens, output_tokens).
        timing_ms: Total execution time in milliseconds.
        metadata: Optional additional metadata (model_key, steps, etc.).
        provenance: Optional provenance chain.
        security_flags: Optional security context.

    Returns:
        Dict with trace_id and success status.
    """
    try:
        brain = _get_brain_client()

        trace_id = await brain.log_trace(
            tenant_id=tenant_id,
            agent_id=agent_id,
            session_id=session_id,
            user_id=user_id,
            graph_name=graph_name,
            tool_calls=tool_calls,
            token_usage=token_usage,
            timing_ms=timing_ms,
            security_flags=security_flags or {},
            metadata=metadata or {},
            provenance=provenance or [f"agent:{agent_id}"],
        )

        logger.info(
            "Logged trace %s for %s/%s (%dms, %d steps)",
            trace_id,
            tenant_id,
            graph_name,
            timing_ms,
            len(tool_calls),
        )
        return {
            "success": True,
            "trace_id": trace_id,
            "tenant_id": tenant_id,
            "graph_name": graph_name,
        }
    except Exception as e:
        detail = e.details() if hasattr(e, "details") else str(e)
        code = e.code() if hasattr(e, "code") else ""
        logger.error("Brain trace failed [%s]: %s", code or type(e).__name__, detail)
        return {"success": False, "error": detail}


# ============================================================================
# Tool: record_execution_episode
# ============================================================================


@tool
async def record_execution_episode(
    tenant_id: str,
    user_id: str,
    session_id: str,
    agent_id: str,
    user_query: str,
    final_answer: str,
    trace_id: str = "",
    tool_calls: list[dict[str, Any]] | None = None,
    token_usage: dict[str, int] | None = None,
    timing_ms: int = 0,
    platform: str = "",
) -> dict[str, Any]:
    """Record an execution episode in Brain's episodic memory.

    Creates a rich episodic memory entry summarizing the agent's execution.
    This feeds into ContextView dashboard and can be recalled later.

    Args:
        tenant_id: Tenant identifier.
        user_id: User identifier.
        session_id: Session identifier.
        agent_id: Agent/graph identifier.
        user_query: Original user question/task.
        final_answer: Agent's final response summary.
        trace_id: Optional trace_id from log_execution_trace.
        tool_calls: Optional tool call summaries.
        token_usage: Optional total token usage.
        timing_ms: Total execution time in ms.
        platform: Platform identifier (e.g. "contextmed", "grpc").

    Returns:
        Dict with episode_id and success status.
    """
    try:
        brain = _get_brain_client()

        task_summary = (user_query[:500] + "...") if len(user_query) > 500 else user_query
        outcome_summary = (final_answer[:500] + "...") if len(final_answer) > 500 else final_answer
        tc = tool_calls or []

        episode_content = (
            f"User Task: {task_summary or 'No human query found'}\n\n"
            f"Outcome: {outcome_summary or 'Agent completed with tool calls only'}\n\n"
            f"Stats: {len(tc)} tool calls, {timing_ms}ms"
        )

        episode_id = await brain.add_episode(
            tenant_id=tenant_id,
            user_id=user_id,
            content=episode_content,
            session_id=session_id,
            metadata={
                "event_type": "agent_execution",
                "agent_id": agent_id,
                "trace_id": trace_id,
                "status": "completed",
                "user_query": user_query[:2000],
                "final_answer": final_answer[:2000],
                "tool_calls": tc,
                "token_usage": token_usage or {},
                "duration_ms": timing_ms,
                "platform": platform,
            },
        )

        logger.info("Recorded episode %s for session %s", episode_id, session_id)
        return {
            "success": True,
            "episode_id": episode_id,
        }
    except Exception as e:
        detail = e.details() if hasattr(e, "details") else str(e)
        code = e.code() if hasattr(e, "code") else ""
        logger.error("Brain episode failed [%s]: %s", code or type(e).__name__, detail)
        return {"success": False, "error": detail}


# ============================================================================
# Auto-register tools
# ============================================================================

_TRACE_TOOLS = [
    log_execution_trace,
    record_execution_episode,
]

for _t in _TRACE_TOOLS:
    register_tool(_t)

logger.info("Registered %d Brain trace tools", len(_TRACE_TOOLS))

__all__ = [
    "log_execution_trace",
    "record_execution_episode",
]

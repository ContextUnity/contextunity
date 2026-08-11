"""Brain Trace Tools for Router graphs.

Uses the same BrainClient singleton as brain_memory_tools.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient

from contextunity.core import get_contextunit_logger

from contextunity.router.core.conversation_history import append_router_conversation_record
from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools import register_tool
from contextunity.router.modules.tools.brain_trace_payloads import (
    _conversation_record_metadata,
)
from contextunity.router.modules.tools.schemas import (
    ConversationRecordResult,
    ToolCallSummary,
    TotalTokenUsage,
)

logger = get_contextunit_logger(__name__)

# Per-tenant BrainClient cache — each tenant gets a properly scoped client
_brain_clients: dict[str, BrainClient] = {}
_brain_client_token_ids: dict[str, str] = {}


def _auth_token_id(token: object | None) -> str:
    if token is None:
        return ""
    token_id = getattr(token, "token_id", None)
    return token_id if isinstance(token_id, str) else ""


def _get_brain_client(tenant_id: str) -> BrainClient:
    """Get or create BrainClient for a specific tenant.

    Uses the verified ``ContextToken`` from the current gRPC auth context.
    Recreates the client when the active token changes (rotation / new user).
    """
    from contextunity.router.modules.tools.auth_context import resolve_tool_context_token

    auth_token = resolve_tool_context_token()
    token_key = _auth_token_id(auth_token)
    cached_key = _brain_client_token_ids.get(tenant_id)
    if tenant_id in _brain_clients and cached_key == token_key:
        return _brain_clients[tenant_id]

    from contextunity.core.sdk import BrainClient

    _brain_clients[tenant_id] = BrainClient(
        tenant_id=tenant_id,
        token=auth_token,
    )
    _brain_client_token_ids[tenant_id] = token_key
    return _brain_clients[tenant_id]


def get_brain_trace_client(tenant_id: str) -> BrainClient:
    """Return the authenticated tenant-scoped Brain trace client."""
    return _get_brain_client(tenant_id)


# ============================================================================
# Tool: record_execution_conversation_record
# ============================================================================


@tool
async def record_execution_conversation_record(
    tenant_id: str,
    user_id: str | None,
    session_id: str,
    agent_id: str,
    user_query: str,
    final_answer: str,
    trace_id: str = "",
    tool_calls: list[ToolCallSummary] | None = None,
    token_usage: TotalTokenUsage | None = None,
    timing_ms: int = 0,
    platform: str = "",
) -> ConversationRecordResult:
    """Record an execution conversation_record in Brain's conversation history memory.

    Creates a rich conversation history memory entry summarizing the agent's execution.
    This feeds into ContextForge and can be recalled later.

    Use this tool only when conversation history must be recorded separately
    from typed terminal-trace finalization.

    Args:
        tenant_id: Tenant identifier.
        user_id: User identifier.
        session_id: Session identifier.
        agent_id: Agent/graph identifier.
        user_query: Original user question/task.
        final_answer: Agent's final response summary.
        trace_id: Optional trace ID from typed terminal finalization.
        tool_calls: Optional tool call summaries.
        token_usage: Optional total token usage.
        timing_ms: Total execution time in ms.
        platform: Platform identifier (e.g. "contextmed", "grpc").

    Returns:
        Dict with conversation_record_id and success status.
    """
    try:
        if user_id is None:
            return {"success": False, "error": "conversation history requires user_id"}
        brain = _get_brain_client(tenant_id)
        task_summary = (user_query[:500] + "...") if len(user_query) > 500 else user_query
        outcome_summary = (final_answer[:500] + "...") if len(final_answer) > 500 else final_answer

        conversation_record_content = (
            f"User Task: {task_summary or 'No human query found'}\n\n"
            f"Outcome: {outcome_summary or 'Agent completed with tool calls only'}\n\n"
            f"Stats: {len(tool_calls or [])} tool calls, {timing_ms}ms"
        )

        usage: TotalTokenUsage = token_usage or TotalTokenUsage()
        conversation_record_ref = await append_router_conversation_record(
            brain,
            tenant_id=tenant_id,
            user_id=user_id,
            content=conversation_record_content,
            session_id=session_id,
            graph_run_id=trace_id or None,
            idempotency_key=f"router:execution:{trace_id or session_id}",
            metadata=_conversation_record_metadata(
                agent_id=agent_id,
                trace_id=trace_id,
                user_query=user_query,
                final_answer=final_answer,
                tool_calls=tool_calls or [],
                token_usage=usage,
                timing_ms=timing_ms,
                platform=platform,
                iterations=0,
            ),
        )

        conversation_record_id = str(conversation_record_ref.record_id)
        logger.info(
            "Recorded conversation_record %s for session %s", conversation_record_id, session_id
        )
        return {
            "success": True,
            "conversation_record_id": conversation_record_id,
        }
    except Exception as e:
        detail_attr = getattr(e, "details", None)
        detail = str(detail_attr() if callable(detail_attr) else (detail_attr or e))
        code_attr = getattr(e, "code", None)
        code = str(code_attr() if callable(code_attr) else (code_attr or type(e).__name__))
        logger.error("Brain conversation_record failed [%s]: %s", code, detail)
        return {"success": False, "error": detail}


# ============================================================================
# Auto-register tools
# ============================================================================

_DISCOVERABLE_TRACE_TOOLS = [
    record_execution_conversation_record,
]

for _t in _DISCOVERABLE_TRACE_TOOLS:
    register_tool(_t)

logger.info("Registered %d Brain trace tools", len(_DISCOVERABLE_TRACE_TOOLS))

__all__ = [
    "record_execution_conversation_record",
]

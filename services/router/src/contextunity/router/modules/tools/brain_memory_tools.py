"""Brain Memory Tools for Dispatcher Agent.

Provides persistent memory operations backed by contextunity.brain via SDK.
These tools expose conversation history memory and entity (fact) storage to LLM agents.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.sdk.conversation import (
    ConversationRecord,
    ConversationRecordWire,
    conversation_record_to_wire,
)
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.router.core.conversation_history import append_router_conversation_record
from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools.schemas import MemoryRecallResult, MemoryStoreResult

logger = get_contextunit_logger(__name__)


def _conversation_record_json_rows(
    conversation_records: list[ConversationRecord],
) -> list[ConversationRecordWire]:
    return [conversation_record_to_wire(record) for record in conversation_records]


# Per-tenant BrainClient cache — each tenant gets a properly scoped client
_brain_clients: dict[str, BrainClient] = {}
_brain_client_token_ids: dict[str, str] = {}


def _auth_token_id(token: ContextToken | None) -> str:
    if token is None:
        return ""
    return token.token_id


def _get_brain_client(tenant_id: str) -> BrainClient:
    """Get or create BrainClient for a specific tenant.

    Uses the verified ``ContextToken`` from the current gRPC auth context.
    The token is already verified by the interceptor — no re-signing needed.

    Memory operations require ``memory:write``, which is granted to
    the primary client token.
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


# ============================================================================
# Conversation History Memory Tools
# ============================================================================


@tool
async def remember_conversation(
    content: str,
    user_id: str,
    session_id: str,
    tenant_id: str,
    metadata: JsonDict | None = None,
) -> MemoryStoreResult:
    """Store a conversation conversation_record in long-term memory.

    Use this to persist important interaction moments that should be
    remembered across sessions. Good candidates for conversation_records:
    - Key decisions made by the user
    - Important questions and their answers
    - Completed tasks or milestones
    - User preferences expressed during conversation

    Args:
        content: Conversation Record summary (what happened)
        user_id: User identifier
        session_id: Current session identifier
        tenant_id: Tenant identifier for isolation
        metadata: Optional additional context

    Returns:
        Dict with conversation_record_id and success status
    """
    try:
        brain = _get_brain_client(tenant_id)
        conversation_record_ref = await append_router_conversation_record(
            brain,
            tenant_id=tenant_id,
            user_id=user_id,
            content=content,
            session_id=session_id,
            metadata=metadata,
        )
        conversation_record_id = str(conversation_record_ref.record_id)
        logger.info("Stored conversation_record %s for user %s", conversation_record_id, user_id)
        return MemoryStoreResult(
            success=True,
            conversation_record_id=conversation_record_id,
            user_id=user_id,
        )
    except Exception as e:
        logger.error("Failed to store conversation_record: %s", e)
        return MemoryStoreResult(success=False, error=str(e))


@tool
async def recall_conversation_history(
    user_id: str,
    tenant_id: str,
    limit: int = 5,
) -> MemoryStoreResult:
    """Recall recent conversation conversation_records from long-term memory.

    Use this to retrieve past interactions with a user, providing
    conversational continuity across sessions.

    Args:
        user_id: User identifier
        tenant_id: Tenant identifier for isolation
        limit: Maximum number of conversation_records to retrieve (default: 5)

    Returns:
        Dict with list of conversation_records (content, created_at, metadata)
    """
    try:
        brain = _get_brain_client(tenant_id)
        conversation_records = await brain.query_conversation_history(
            tenant_id=tenant_id,
            projection="recent",
            user_id=user_id,
            limit=limit,
        )
        logger.info(
            "Retrieved %d conversation_records for user %s", len(conversation_records), user_id
        )
        return MemoryStoreResult(
            success=True,
            conversation_records=_conversation_record_json_rows(conversation_records),
            count=len(conversation_records),
            user_id=user_id,
        )
    except Exception as e:
        logger.error("Failed to recall conversation_records: %s", e)
        return MemoryStoreResult(success=False, error=str(e), conversation_records=[])


# ============================================================================
# BrainCell fact tools
# ============================================================================


@tool
async def learn_fact(
    user_id: str,
    key: str,
    value: str,
    tenant_id: str,
    confidence: float = 1.0,
) -> MemoryRecallResult:
    """Store a persistent fact about the user.

    Use this to remember user preferences, attributes, and other
    long-term knowledge. Facts persist indefinitely and are
    automatically updated if the same key is stored again.

    Good candidates for facts:
    - User language preference
    - Professional role / specialty
    - Communication style preference
    - Known constraints or requirements

    Args:
        user_id: User identifier
        key: Fact key (e.g., "language", "specialty", "timezone")
        value: Fact value
        tenant_id: Tenant identifier for isolation
        confidence: Confidence score 0-1 (default: 1.0 = certain)

    Returns:
        Dict with success status
    """
    try:
        brain = _get_brain_client(tenant_id)
        await brain.upsert_cell(
            tenant_id=tenant_id,
            user_id=user_id,
            cell_kind="fact",
            content=str(value),
            metadata={"fact_key": key, "fact_value": value, "confidence": confidence},
            source_type="tool",
        )
        logger.info("Stored fact cell %s=%s for user %s", key, value, user_id)
        return MemoryRecallResult(
            success=True,
            key=key,
            value=value,
            user_id=user_id,
        )
    except Exception as e:
        logger.error("Failed to store fact cell: %s", e)
        return MemoryRecallResult(success=False, error=str(e))


@tool
async def recall_facts(
    user_id: str,
    tenant_id: str,
) -> MemoryRecallResult:
    """Recall all known facts about a user.

    Use this to retrieve persistent knowledge about a user,
    including preferences, attributes, and context accumulated
    over time from previous interactions.

    Args:
        user_id: User identifier
        tenant_id: Tenant identifier for isolation

    Returns:
        Dict with facts mapping (key -> value)
    """
    try:
        brain = _get_brain_client(tenant_id)
        cells = await brain.query_cells(
            tenant_id=tenant_id,
            user_id=user_id,
            limit=50,
        )
        _memory_fact_kinds = frozenset({"fact", "preference", "entity"})
        facts: dict[str, str] = {}
        for c in cells:
            kind = c.get("cell_kind")
            if isinstance(kind, str) and kind not in _memory_fact_kinds:
                continue
            meta = c.get("metadata")
            if is_json_dict(meta):
                k = meta.get("fact_key")
                v = meta.get("fact_value")
                if k is not None:
                    facts[str(k)] = str(v) if v is not None else ""
                    continue
            content = c.get("content")
            if isinstance(content, str) and content.strip():
                cell_id = c.get("id")
                key = str(cell_id) if cell_id is not None else content.strip()[:32]
                facts[key] = content.strip()
        logger.info("Retrieved %d fact cells for user %s", len(facts), user_id)
        return MemoryRecallResult(
            success=True,
            facts=facts,
            count=len(facts),
            user_id=user_id,
        )
    except Exception as e:
        logger.error("Failed to recall fact cells: %s", e)
        return MemoryRecallResult(success=False, error=str(e), facts={})


__all__ = [
    "remember_conversation",
    "recall_conversation_history",
    "learn_fact",
    "recall_facts",
]

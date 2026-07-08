"""Brain Memory Tools for Dispatcher Agent.

Provides persistent memory operations backed by contextunity.brain via SDK.
These tools expose episodic memory and entity (fact) storage to LLM agents.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.types import JsonDict, is_json_dict, is_json_value, is_object_dict

from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools.schemas import MemoryRecallResult, MemoryStoreResult

logger = get_contextunit_logger(__name__)


def _episode_json_rows(episodes: Sequence[object]) -> list[JsonDict]:
    rows: list[JsonDict] = []
    for episode in episodes:
        if is_json_dict(episode):
            rows.append(episode)
            continue
        if not is_object_dict(episode):
            continue
        row: JsonDict = {}
        valid = True
        for key, value in episode.items():
            if is_json_value(value):
                row[str(key)] = value
            else:
                valid = False
                break
        if valid:
            rows.append(row)
    return rows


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
# Episodic Memory Tools
# ============================================================================


@tool
async def remember_episode(
    content: str,
    user_id: str,
    session_id: str,
    tenant_id: str = "default",
    metadata: JsonDict | None = None,
) -> MemoryStoreResult:
    """Store a conversation episode in long-term memory.

    Use this to persist important interaction moments that should be
    remembered across sessions. Good candidates for episodes:
    - Key decisions made by the user
    - Important questions and their answers
    - Completed tasks or milestones
    - User preferences expressed during conversation

    Args:
        content: Episode summary (what happened)
        user_id: User identifier
        session_id: Current session identifier
        tenant_id: Tenant identifier for isolation
        metadata: Optional additional context

    Returns:
        Dict with episode_id and success status
    """
    try:
        brain = _get_brain_client(tenant_id)
        episode_id = await brain.add_episode(
            tenant_id=tenant_id,
            user_id=user_id,
            content=content,
            session_id=session_id,
            metadata=metadata,
        )
        logger.info("Stored episode %s for user %s", episode_id, user_id)
        return MemoryStoreResult(
            success=True,
            episode_id=episode_id,
            user_id=user_id,
        )
    except Exception as e:
        logger.error("Failed to store episode: %s", e)
        return MemoryStoreResult(success=False, error=str(e))


@tool
async def recall_episodes(
    user_id: str,
    tenant_id: str = "default",
    limit: int = 5,
) -> MemoryStoreResult:
    """Recall recent conversation episodes from long-term memory.

    Use this to retrieve past interactions with a user, providing
    conversational continuity across sessions.

    Args:
        user_id: User identifier
        tenant_id: Tenant identifier for isolation
        limit: Maximum number of episodes to retrieve (default: 5)

    Returns:
        Dict with list of episodes (content, created_at, metadata)
    """
    try:
        brain = _get_brain_client(tenant_id)
        episodes = await brain.get_recent_episodes(
            tenant_id=tenant_id,
            user_id=user_id,
            limit=limit,
        )
        logger.info("Retrieved %d episodes for user %s", len(episodes), user_id)
        return MemoryStoreResult(
            success=True,
            episodes=_episode_json_rows(episodes),
            count=len(episodes),
            user_id=user_id,
        )
    except Exception as e:
        logger.error("Failed to recall episodes: %s", e)
        return MemoryStoreResult(success=False, error=str(e), episodes=[])


# ============================================================================
# BrainCell fact tools
# ============================================================================


@tool
async def learn_fact(
    user_id: str,
    key: str,
    value: str,
    tenant_id: str = "default",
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
    tenant_id: str = "default",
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
    "remember_episode",
    "recall_episodes",
    "learn_fact",
    "recall_facts",
]

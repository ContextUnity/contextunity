"""Brain Platform Tools — executors for compiled graph nodes.

Registers brain_search, brain_memory_read/write, brain_blackboard_read/write,
brain_kg_query, brain_upsert into PlatformToolRegistry.

Each tool wraps BrainClient SDK calls with proper tenant isolation.
"""

from __future__ import annotations

from typing import Any, Literal

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel, Field

logger = get_contextunit_logger(__name__)

# Per-tenant BrainClient cache — same pattern as modules/tools/brain_memory_tools.py
_brain_clients: dict[str, object] = {}


def _get_brain_client(tenant_id: str = "default"):
    """Get or create BrainClient for a specific tenant."""
    if tenant_id not in _brain_clients:
        from contextunity.core.sdk import BrainClient

        from contextunity.router.core.brain_token import get_brain_service_token

        _brain_clients[tenant_id] = BrainClient(
            tenant_id=tenant_id,
            token=get_brain_service_token(),
        )
    return _brain_clients[tenant_id]


# ── Config Schemas ──────────────────────────────────────────────────


class BrainSearchConfig(BaseModel, frozen=True):
    """Config for brain_search tool."""

    model_config = {"extra": "forbid"}

    top_k: int = Field(default=10, ge=1, le=100)
    similarity_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    collection: str = "default"
    rerank: bool = False
    rerank_model: str | None = None
    filter_metadata: dict[str, Any] | None = None


class BrainMemoryReadConfig(BaseModel, frozen=True):
    """Config for brain_memory_read tool."""

    model_config = {"extra": "forbid"}

    last_n: int = Field(default=5, ge=1, le=50)
    memory_scope: str = "default"
    user_id: str | None = None


class BrainMemoryWriteConfig(BaseModel, frozen=True):
    """Config for brain_memory_write tool."""

    model_config = {"extra": "forbid"}

    memory_scope: str = "default"
    user_id: str | None = None
    ttl: int | None = None


class BrainBlackboardWriteConfig(BaseModel, frozen=True):
    """Config for brain_blackboard_write tool."""

    model_config = {"extra": "forbid"}

    scope_path: str
    ttl_seconds: int | None = None
    created_by: str | None = None


class BrainBlackboardReadConfig(BaseModel, frozen=True):
    """Config for brain_blackboard_read tool."""

    model_config = {"extra": "forbid"}

    ids: list[str]


class BrainKGQueryConfig(BaseModel, frozen=True):
    """Config for brain_kg_query tool."""

    model_config = {"extra": "forbid"}

    entity: str | None = None
    direction: Literal["both", "inbound", "outbound"] = "both"
    depth: int = Field(default=1, ge=1, le=5)


class BrainUpsertConfig(BaseModel, frozen=True):
    """Config for brain_upsert tool."""

    model_config = {"extra": "forbid"}

    collection: str = "default"
    metadata_schema: dict[str, Any] | None = None


# ── Executor Functions ──────────────────────────────────────────────


async def _brain_search_executor(
    state: dict[str, Any], config: BrainSearchConfig
) -> dict[str, Any]:
    """Execute brain vector search."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    client = _get_brain_client(tenant_id)

    # Extract query from state — try last user message
    messages = state.get("messages", [])
    query = ""
    if messages:
        last_msg = messages[-1]
        if isinstance(last_msg, dict):
            query = last_msg.get("content", "")
        elif hasattr(last_msg, "content"):
            query = last_msg.content

    # Check for state_input_key content
    for key in ("query", "search_query"):
        if key in state and state[key]:
            query = state[key]
            break

    results = await client.search(
        query=query,
        tenant_id=tenant_id,
        collection=config.collection,
        top_k=config.top_k,
        min_score=config.similarity_threshold,
        rerank=config.rerank,
    )

    return {"results": results, "query": query, "top_k": config.top_k}


async def _brain_memory_read_executor(
    state: dict[str, Any], config: BrainMemoryReadConfig
) -> dict[str, Any]:
    """Read episodic memory and user facts."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    user_id = config.user_id or state.get("user_id", "anonymous")

    client = _get_brain_client(tenant_id)

    episodes = await client.get_recent_episodes(
        tenant_id=tenant_id,
        user_id=user_id,
        limit=config.last_n,
    )

    facts = await client.get_user_facts(
        tenant_id=tenant_id,
        user_id=user_id,
    )

    return {
        "episodes": episodes,
        "facts": facts,
        "user_id": user_id,
    }


async def _brain_memory_write_executor(
    state: dict[str, Any], config: BrainMemoryWriteConfig
) -> dict[str, Any]:
    """Write episodic memory."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    user_id = config.user_id or state.get("user_id", "anonymous")
    session_id = state.get("session_id", "")

    # Extract content to remember
    content = state.get("final_output", state.get("messages", [{}])[-1:])
    if isinstance(content, dict):
        content = str(content)
    elif isinstance(content, list) and content:
        msg = content[-1]
        content = msg.get("content", str(msg)) if isinstance(msg, dict) else str(msg)

    client = _get_brain_client(tenant_id)

    episode_id = await client.add_episode(
        tenant_id=tenant_id,
        user_id=user_id,
        content=str(content),
        session_id=session_id,
    )

    return {
        "success": True,
        "episode_id": episode_id,
        "user_id": user_id,
    }


async def _brain_blackboard_write_executor(
    state: dict[str, Any], config: BrainBlackboardWriteConfig
) -> dict[str, Any]:
    """Write data to the blackboard (pass-by-reference)."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    # Collect content from state — try input key, fallback to full state snapshot
    content = {}
    for key in ("classification", "analysis", "final_output"):
        if key in state and state[key]:
            content = state[key] if isinstance(state[key], dict) else {"data": state[key]}
            break

    if not content:
        content = {
            k: v
            for k, v in state.items()
            if not k.startswith("__") and k not in ("messages", "tenant_id")
        }

    client = _get_brain_client(tenant_id)

    result = await client.write_blackboard(
        tenant_id=tenant_id,
        scope_path=config.scope_path,
        content=content,
        ttl_seconds=config.ttl_seconds,
        created_by=config.created_by,
    )

    return result


async def _brain_blackboard_read_executor(
    state: dict[str, Any], config: BrainBlackboardReadConfig
) -> dict[str, Any]:
    """Read blackboard records by UUID."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    client = _get_brain_client(tenant_id)

    result = await client.read_blackboard(
        ids=config.ids,
        tenant_id=tenant_id,
    )

    return result


async def _brain_kg_query_executor(
    state: dict[str, Any], config: BrainKGQueryConfig
) -> dict[str, Any]:
    """Query the knowledge graph."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    entity = config.entity or state.get("entity", "")

    client = _get_brain_client(tenant_id)

    results = await client.query_kg(
        tenant_id=tenant_id,
        entity=entity,
        direction=config.direction,
        depth=config.depth,
    )

    return {"results": results, "entity": entity}


async def _brain_upsert_executor(
    state: dict[str, Any], config: BrainUpsertConfig
) -> dict[str, Any]:
    """Upsert a document into Brain."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_brain_client(tenant_id)

    result = await client.upsert(
        tenant_id=tenant_id,
        content=str(content),
        collection=config.collection,
        metadata=config.metadata_schema,
    )

    return {"success": True, "result": result}


# ── Registration ────────────────────────────────────────────────────


def register_brain_tools(registry) -> None:
    """Register all Brain tools into a PlatformToolRegistry."""
    registry.register(
        binding="brain_search",
        executor=_brain_search_executor,
        config_schema=BrainSearchConfig,
        required_scopes=["brain:read"],
    )
    registry.register(
        binding="brain_memory_read",
        executor=_brain_memory_read_executor,
        config_schema=BrainMemoryReadConfig,
        required_scopes=["memory:read"],
    )
    registry.register(
        binding="brain_memory_write",
        executor=_brain_memory_write_executor,
        config_schema=BrainMemoryWriteConfig,
        required_scopes=["memory:write"],
    )
    registry.register(
        binding="brain_blackboard_write",
        executor=_brain_blackboard_write_executor,
        config_schema=BrainBlackboardWriteConfig,
        required_scopes=["brain:write"],
    )
    registry.register(
        binding="brain_blackboard_read",
        executor=_brain_blackboard_read_executor,
        config_schema=BrainBlackboardReadConfig,
        required_scopes=["brain:read"],
    )
    registry.register(
        binding="brain_kg_query",
        executor=_brain_kg_query_executor,
        config_schema=BrainKGQueryConfig,
        required_scopes=["brain:read"],
    )
    registry.register(
        binding="brain_upsert",
        executor=_brain_upsert_executor,
        config_schema=BrainUpsertConfig,
        required_scopes=["brain:write"],
    )


__all__ = [
    "register_brain_tools",
    "BrainSearchConfig",
    "BrainMemoryReadConfig",
    "BrainMemoryWriteConfig",
    "BrainBlackboardWriteConfig",
    "BrainBlackboardReadConfig",
    "BrainKGQueryConfig",
    "BrainUpsertConfig",
]

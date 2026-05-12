"""Executor functions for Brain platform tools."""

from contextunity.core.exceptions import SecurityError

from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.types import GraphState, JsonMetadata

from ..helpers.base import resolve_tenant_and_token
from ..helpers.contracts import PlatformResult
from .client import _get_brain_client
from .schemas import (
    BrainBlackboardReadConfig,
    BrainBlackboardWriteConfig,
    BrainKGQueryConfig,
    BrainMemoryReadConfig,
    BrainMemoryWriteConfig,
    BrainSearchConfig,
    BrainUpsertConfig,
)


async def _brain_search_executor(state: GraphState, config: BrainSearchConfig) -> PlatformResult:
    """Execute brain vector search."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_search")

    client = _get_brain_client(tenant_id, access_token)

    # Extract query from state — try dynamic bucket first, then last user message
    query_val = read_state_input(state, "query") or read_state_input(state, "search_query")
    if isinstance(query_val, str):
        query = query_val
    else:
        query = ""
        messages = state.get("messages", [])
        if messages:
            last_msg = messages[-1]
            if isinstance(last_msg, dict):
                raw = last_msg.get("content", "")
                query = str(raw)
            elif hasattr(last_msg, "content"):
                query = str(last_msg.content)

    results = await client.search(
        tenant_id=tenant_id,
        query_text=query,
        limit=config.top_k,
        source_types=[config.collection] if config.collection else [],
    )

    return {"results": results, "query": query, "top_k": config.top_k}


async def _brain_memory_read_executor(
    state: GraphState, config: BrainMemoryReadConfig
) -> PlatformResult:
    """Read episodic memory and user facts."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_memory_read")
    token_user_id = getattr(access_token, "user_id", None)
    if token_user_id is None:
        raise SecurityError("brain_memory_read requires a user-bound token")
    user_id = token_user_id

    client = _get_brain_client(tenant_id, access_token)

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
    state: GraphState, config: BrainMemoryWriteConfig
) -> PlatformResult:
    """Write episodic memory."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_memory_write")
    token_user_id = getattr(access_token, "user_id", None)
    if token_user_id is None:
        raise SecurityError("brain_memory_write requires a user-bound token")
    user_id = token_user_id
    session_id = state.get("session_id", "")

    # Extract content to remember
    content = state.get("final_output", state.get("messages", [{}])[-1:])
    if isinstance(content, dict):
        content = str(content)
    elif isinstance(content, list) and content:
        msg = content[-1]
        content = msg.get("content", str(msg)) if isinstance(msg, dict) else str(msg)

    client = _get_brain_client(tenant_id, access_token)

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
    state: GraphState, config: BrainBlackboardWriteConfig
) -> PlatformResult:
    """Write data to the blackboard (pass-by-reference).

    NOTE: Requires BrainClient.write_blackboard() — planned SDK extension.
    """
    from contextunity.core.exceptions import PlatformServiceError

    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_blackboard_write")

    # Collect content from dynamic bucket first, then known state fields
    content: JsonMetadata = {}
    for key in ("classification", "analysis"):
        val = read_state_input(state, key)
        if val is not None:
            if isinstance(val, dict):
                content = {str(k): v for k, v in val.items()}
            else:
                content = {"data": val}
            break

    if not content:
        final = state.get("final_output")
        if isinstance(final, dict) and final:
            content = {str(k): v for k, v in final.items()}

    if not content:
        content = {
            k: v
            for k, v in dict(state).items()
            if not k.startswith("__") and k not in ("messages", "tenant_id")
        }

    client = _get_brain_client(tenant_id, access_token)
    write_fn = getattr(client, "write_blackboard", None)
    if write_fn is None:
        raise PlatformServiceError(
            message="BrainClient does not yet support write_blackboard",
            service_name="brain",
        )

    result = await write_fn(
        tenant_id=tenant_id,
        scope_path=config.scope_path,
        content=content,
        ttl_seconds=config.ttl_seconds,
        created_by=config.created_by,
    )

    return result if isinstance(result, dict) else {}


async def _brain_blackboard_read_executor(
    state: GraphState, config: BrainBlackboardReadConfig
) -> PlatformResult:
    """Read blackboard records by UUID.

    NOTE: Requires BrainClient.read_blackboard() — planned SDK extension.
    """
    from contextunity.core.exceptions import PlatformServiceError

    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_blackboard_read")

    client = _get_brain_client(tenant_id, access_token)
    read_fn = getattr(client, "read_blackboard", None)
    if read_fn is None:
        raise PlatformServiceError(
            message="BrainClient does not yet support read_blackboard",
            service_name="brain",
        )

    result = await read_fn(ids=config.ids, tenant_id=tenant_id)
    return result if isinstance(result, dict) else {}


async def _brain_kg_query_executor(state: GraphState, config: BrainKGQueryConfig) -> PlatformResult:
    """Query the knowledge graph.

    NOTE: Requires BrainClient.query_kg() — planned SDK extension.
    """
    from contextunity.core.exceptions import PlatformServiceError

    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_kg_query")

    entity_val = read_state_input(state, "entity")
    entity = entity_val if isinstance(entity_val, str) else (config.entity or "")

    client = _get_brain_client(tenant_id, access_token)
    query_fn = getattr(client, "query_kg", None)
    if query_fn is None:
        raise PlatformServiceError(
            message="BrainClient does not yet support query_kg",
            service_name="brain",
        )

    results = await query_fn(
        tenant_id=tenant_id,
        entity=entity,
        direction=config.direction,
        depth=config.depth,
    )

    return {"results": results, "entity": entity}


async def _brain_upsert_executor(state: GraphState, config: BrainUpsertConfig) -> PlatformResult:
    """Upsert a document into Brain."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_upsert")

    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_brain_client(tenant_id, access_token)

    result = await client.upsert(
        tenant_id=tenant_id,
        content=str(content),
        source_type=config.collection,
        metadata=config.metadata_schema,
    )

    return {"success": True, "result": result}

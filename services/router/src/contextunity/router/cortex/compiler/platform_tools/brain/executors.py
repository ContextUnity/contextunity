"""Executor functions for Brain platform tools."""

import json
from typing import Any

from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.sdk.responses import EpisodeRecord
from contextunity.core.types import (
    ContextUnitPayload,
    JsonDict,
    is_json_dict,
    is_json_value,
    is_object_dict,
)
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.types import GraphState

from ..helpers.base import resolve_tenant_and_token
from ..helpers.contracts import PlatformResult
from ..helpers.state import get_last_message_text
from .client import BrainKnowledgeGraphClient, get_brain_client
from .schemas import (
    BrainBlackboardReadConfig,
    BrainBlackboardWriteConfig,
    BrainKGQueryConfig,
    BrainMemoryReadConfig,
    BrainMemoryWriteConfig,
    BrainSearchConfig,
    BrainSynapseQueryConfig,
    BrainSynapseRecordConfig,
    BrainSynapseUpdateQConfig,
    BrainUpsertConfig,
)

_get_brain_client = get_brain_client

_MEMORY_FACT_CELL_KINDS = frozenset({"fact", "preference", "entity"})


def _memory_fact_cell_kind(cell: ContextUnitPayload) -> str | None:
    kind = cell.get("cell_kind")
    if isinstance(kind, str) and kind:
        return kind
    meta = cell.get("metadata")
    if is_json_dict(meta):
        nested = meta.get("cell_kind")
        if isinstance(nested, str) and nested:
            return nested
    return None


def _cells_to_fact_map(cells: list[ContextUnitPayload]) -> JsonDict:
    """Map BrainCell facts to the key/value dict consumed by memory injection."""
    facts: JsonDict = {}
    for index, cell in enumerate(cells):
        kind = _memory_fact_cell_kind(cell)
        if kind is not None and kind not in _MEMORY_FACT_CELL_KINDS:
            continue
        meta = cell.get("metadata")
        if is_json_dict(meta):
            key = meta.get("fact_key")
            value = meta.get("fact_value")
            if key is not None:
                facts[str(key)] = str(value) if value is not None else ""
                continue
        content = cell.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        cell_id = cell.get("id")
        fallback_key = str(cell_id) if cell_id is not None else f"{kind or 'fact'}:{index}"
        facts[fallback_key] = content.strip()
    return facts


def _synapse_q_update_requested(config: BrainSynapseUpdateQConfig) -> bool:
    return (
        config.q_action is not None
        or config.q_hypothesis is not None
        or config.q_relevance is not None
    )


async def _emit_memory_injection_failed(
    exc: BaseException, *, tenant_id: str, component: str
) -> None:
    """Dispatch a typed ``memory_injection_failed`` event with the shared
    DebugBus-ready envelope shape (``contextunity.core.faults.fault_event``)
    and mirror it into Router DLQ-0 for replay while Event Journal is still
    a later-phase target.
    """
    from contextunity.core.faults import fault_event

    from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event

    event = fault_event(
        exc,
        event_type="memory_injection_failed",
        error_code="memory_injection.brain_call_failed",
        tenant_id=tenant_id,
        service="ContextRouter",
        component=component,
    )
    try:
        dispatch_custom_event("memory_injection_failed", event)
    except RuntimeError:
        pass
    await write_router_dlq_event(event)


async def brain_search_executor(state: GraphState, config: BrainSearchConfig) -> PlatformResult:
    """Execute brain vector search."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_search")

    client = _get_brain_client(tenant_id, access_token)

    query_val = read_state_input(state, "query") or read_state_input(state, "search_query")
    if isinstance(query_val, str) and query_val:
        query = query_val
    else:
        query = get_last_message_text(state)

    results = await client.search(
        tenant_id=tenant_id,
        query_text=query,
        limit=config.top_k,
        source_types=[config.collection] if config.collection else [],
    )

    return {"results": results, "query": query, "top_k": config.top_k}


def _structured_cache_key(*parts: Any) -> str:
    """Serialize cache-key parts as a JSON array (stable, separator-safe).

    Prefer this over ``"|".join(...)`` so IDs/scopes that contain ``|``
    (or values that stringify to ``"None"``) cannot collide.
    """
    return json.dumps(list(parts), separators=(",", ":"), sort_keys=False)


def _memory_read_cache_key(tenant_id: str, user_id: str, config: BrainMemoryReadConfig) -> str:
    return _structured_cache_key(
        tenant_id,
        user_id,
        config.include_facts,
        config.include_episodes,
        config.last_n,
        config.facts_limit,
        config.search_depth,
        config.scope_path,
        config.memory_scope,
    )


async def brain_memory_read_executor(
    state: GraphState, config: BrainMemoryReadConfig
) -> PlatformResult:
    """Read episodic memory and/or BrainCell facts, per include_* flags.

    Uses a per-run cache at ``state["dynamic"]["_memory_read_cache"]`` for
    identical parameter sets (Phase 3 M04).
    """
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_memory_read")
    user_id = access_token.user_id
    if not user_id:
        raise SecurityError("brain_memory_read requires a user-bound token")
    if config.user_id is not None and config.user_id != user_id:
        raise SecurityError("brain_memory_read user_id override must match the access token user")

    cache_key = _memory_read_cache_key(tenant_id, user_id, config)
    # Cache lives under state["memory"] when state_output_key is "memory"
    # (default for _memory_load), and under dynamic when callers merge it.
    raw_cache = read_state_input(state, "_memory_read_cache", default={})
    if not is_object_dict(raw_cache) or not raw_cache:
        memory_state = state.get("memory")
        if is_object_dict(memory_state):
            nested = memory_state.get("_memory_read_cache")
            raw_cache = nested if is_object_dict(nested) else {}
    cache = raw_cache if is_object_dict(raw_cache) else {}
    cached = cache.get(cache_key)
    if is_object_dict(cached):
        return {
            **cached,
            "cache_hit": True,
            "_memory_read_cache": cache,
        }

    client = _get_brain_client(tenant_id, access_token)

    episodes: list[EpisodeRecord] = []
    facts: JsonDict = {}
    try:
        if config.include_episodes:
            episodes = await client.get_recent_episodes(
                tenant_id=tenant_id,
                user_id=user_id,
                limit=config.last_n,
            )
        if config.include_facts:
            cells = await client.query_cells(
                tenant_id=tenant_id,
                user_id=user_id,
                limit=config.facts_limit,
                scope_path=config.scope_path,
            )
            facts = _cells_to_fact_map(cells)
    except Exception as exc:
        await _emit_memory_injection_failed(exc, tenant_id=tenant_id, component="brain_memory_read")
        raise

    payload: PlatformResult = {
        "episodes": episodes,
        "facts": facts,
        "user_id": user_id,
        "search_depth": config.search_depth,
        "scope_path": config.scope_path,
        "cache_hit": False,
    }
    return {
        **payload,
        "_memory_read_cache": {**cache, cache_key: payload},
    }


async def brain_memory_write_executor(
    state: GraphState, config: BrainMemoryWriteConfig
) -> PlatformResult:
    """Write episodic memory."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_memory_write")
    user_id = access_token.user_id
    if not user_id:
        raise SecurityError("brain_memory_write requires a user-bound token")
    if config.user_id is not None and config.user_id != user_id:
        raise SecurityError("brain_memory_write user_id override must match the access token user")
    session_id = state.get("session_id", "")

    final = state.get("final_output")
    content = str(final) if final else get_last_message_text(state)

    client = _get_brain_client(tenant_id, access_token)

    episode_id = await client.add_episode(
        tenant_id=tenant_id,
        user_id=user_id,
        content=content,
        session_id=session_id,
    )

    from contextunity.router.cortex.memory.auto_extract import maybe_schedule_auto_extract

    maybe_schedule_auto_extract(state=state, episode_id=episode_id)

    return {
        "success": True,
        "episode_id": episode_id,
        "user_id": user_id,
        "memory_scope": config.memory_scope,
    }


async def brain_blackboard_write_executor(
    state: GraphState, config: BrainBlackboardWriteConfig
) -> PlatformResult:
    """Write data to the blackboard (pass-by-reference)."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_blackboard_write")

    content: ContextUnitPayload = {}
    for key in ("classification", "analysis"):
        val = read_state_input(state, key)
        if val is not None:
            if is_json_dict(val):
                content = dict(val)
            else:
                content = {"data": val}
            break

    if not content:
        final = state.get("final_output")
        if is_json_dict(final):
            content = {str(k): v for k, v in final.items()}

    if not content:
        content = {
            k: v
            for k, v in dict(state).items()
            if not k.startswith("__") and k not in ("messages", "tenant_id")
        }

    client = _get_brain_client(tenant_id, access_token)
    payload = await client.write_blackboard(
        tenant_id=tenant_id,
        scope_path=config.scope_path,
        content=content,
        ttl_seconds=config.ttl_seconds,
        created_by=config.created_by,
    )
    return dict(payload)


async def brain_blackboard_read_executor(
    state: GraphState, config: BrainBlackboardReadConfig
) -> PlatformResult:
    """Read blackboard records by UUID."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_blackboard_read")

    client = _get_brain_client(tenant_id, access_token)
    payload = await client.read_blackboard(
        ids=config.ids,
        tenant_id=tenant_id,
    )
    return dict(payload)


async def brain_kg_query_executor(state: GraphState, config: BrainKGQueryConfig) -> PlatformResult:
    """Query the knowledge graph.

    NOTE: Requires BrainClient.query_kg() — planned SDK extension.
    """
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_kg_query")

    entity_val = read_state_input(state, "entity")
    entity = entity_val if isinstance(entity_val, str) else (config.entity or "")

    client = _get_brain_client(tenant_id, access_token)
    if not isinstance(client, BrainKnowledgeGraphClient):
        raise PlatformServiceError(
            message="BrainClient does not yet support query_kg",
            service_name="brain",
        )

    results = await client.query_kg(
        tenant_id=tenant_id,
        entity=entity,
        direction=config.direction,
        depth=config.depth,
    )

    return {"results": results, "entity": entity}


async def brain_upsert_executor(state: GraphState, config: BrainUpsertConfig) -> PlatformResult:
    """Upsert a document into Brain."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_upsert")

    final = state.get("final_output")
    content = str(final) if final else ""

    client = _get_brain_client(tenant_id, access_token)

    upsert_metadata: JsonDict | None = None
    if config.metadata_schema is not None and is_json_dict(config.metadata_schema):
        upsert_metadata = dict(config.metadata_schema)

    result = await client.upsert(
        tenant_id=tenant_id,
        content=content,
        source_type=config.collection,
        metadata=upsert_metadata,
    )

    return {"success": True, "result": result}


def _synapse_query_cache_key(tenant_id: str, config: BrainSynapseQueryConfig) -> str:
    return _structured_cache_key(
        tenant_id,
        config.action_type,
        config.agent_id,
        config.node_role,
        config.status,
        config.scope_path,
        config.min_q,
        config.limit,
    )


async def brain_synapse_query_executor(
    state: GraphState, config: BrainSynapseQueryConfig
) -> PlatformResult:
    """Query BrainSynapses, reusing a per-run cache for identical parameters.

    The cache lives at ``state["dynamic"]["_synapse_query_cache"]`` — reads
    and writes correctly accumulate across nodes only when this tool's node
    config sets ``state_output_key: "dynamic"`` (as the ``synapse_lookup``
    auto-injected node does); other output keys are not reducer-merged
    across nodes, so repeated calls with a different ``state_output_key``
    each see an empty cache.
    """
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_synapse_query")

    cache_key = _synapse_query_cache_key(tenant_id, config)
    raw_cache = read_state_input(state, "_synapse_query_cache", default={})
    cache = raw_cache if is_object_dict(raw_cache) else {}
    cached = cache.get(cache_key)
    if isinstance(cached, list):
        # Must still propagate the cache forward unchanged — omitting it
        # here would wipe state["dynamic"]["_synapse_query_cache"] on the
        # next node's merge (state_output_key="dynamic" replaces the whole
        # dynamic dict with this return value), losing the cache for any
        # third node even though this one was itself a hit.
        return {"synapses": cached, "cache_hit": True, "_synapse_query_cache": cache}

    client = _get_brain_client(tenant_id, access_token)
    try:
        results = await client.query_synapses(
            tenant_id=tenant_id,
            action_type=config.action_type,
            agent_id=config.agent_id,
            node_role=config.node_role,
            status=config.status,
            scope_path=config.scope_path,
            min_q=config.min_q,
            limit=config.limit,
        )
    except Exception as exc:
        await _emit_memory_injection_failed(
            exc, tenant_id=tenant_id, component="brain_synapse_query"
        )
        raise
    return {
        "synapses": results,
        "cache_hit": False,
        "_synapse_query_cache": {**cache, cache_key: results},
    }


async def brain_synapse_record_executor(
    state: GraphState, config: BrainSynapseRecordConfig
) -> PlatformResult:
    """Record one BrainSynapse learning trace from the graph's own state.

    Reads the action data from ``config.state_input_key`` (falling back to
    ``final_output``), and the producing node's identity from
    ``state["_last_node"]`` — this tool is meant to be wired as the node
    immediately after whichever node's action is being logged, so by the
    time it runs, both are already populated.
    """
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_synapse_record")

    action_data_val = (
        read_state_input(state, config.state_input_key) if config.state_input_key else None
    )
    if is_json_dict(action_data_val):
        action_data: JsonDict = dict(action_data_val)
    elif action_data_val is None:
        final = state.get("final_output")
        action_data = dict(final) if is_json_dict(final) else {}
    elif is_json_value(action_data_val):
        action_data = {"data": action_data_val}
    else:
        action_data = {"data": str(action_data_val)}

    metadata = state.get("metadata", {})
    agent_id = metadata.get("agent_id") or access_token.user_id or "router"
    graph_name = metadata.get("graph_name")
    node_name = state.get("_last_node") or None

    client = _get_brain_client(tenant_id, access_token)
    result = await client.record_synapse(
        tenant_id=tenant_id,
        agent_id=str(agent_id),
        action_type=config.action_type,
        action_data=action_data,
        graph_name=graph_name,
        graph_run_id=state.get("trace_id"),
        node_name=node_name,
        node_role=config.node_role,
        scope_path=config.scope_path,
        fault_class=config.fault_class,
        status=config.status,
        q_action=config.q_action,
        q_hypothesis=config.q_hypothesis,
        q_relevance=config.q_relevance,
        metadata={"source": "router.platform_tool"},
    )
    return dict(result)


async def brain_synapse_update_q_executor(
    state: GraphState, config: BrainSynapseUpdateQConfig
) -> PlatformResult:
    """Update Q-values/fault/status on a Synapse recorded earlier this run.

    The target ``synapse_id`` is read from ``config.state_input_key`` (a
    prior ``brain_synapse_record`` or ``brain_synapse_query`` result), never
    from static manifest config — it does not exist until runtime.
    """
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_synapse_update_q")

    synapse_id_val = read_state_input(state, config.state_input_key)
    if not isinstance(synapse_id_val, str) or not synapse_id_val:
        raise PlatformServiceError(
            message=(
                f"brain_synapse_update_q requires a synapse id at state key "
                f"{config.state_input_key!r}; got {synapse_id_val!r}"
            ),
            service_name="brain",
        )

    review_id_val = read_state_input(state, "review_id")
    event_id_val = read_state_input(state, "event_id")
    review_id = review_id_val if isinstance(review_id_val, str) else None
    event_id = event_id_val if isinstance(event_id_val, str) else None
    if _synapse_q_update_requested(config) and not review_id and not event_id:
        raise PlatformServiceError(
            message="brain_synapse_update_q Q-value changes require review_id or event_id in graph state",
            service_name="brain",
        )

    client = _get_brain_client(tenant_id, access_token)
    result = await client.update_synapse_q(
        synapse_id=synapse_id_val,
        q_action=config.q_action,
        q_hypothesis=config.q_hypothesis,
        q_relevance=config.q_relevance,
        fault_class=config.fault_class,
        status=config.status,
        review_id=review_id,
        event_id=event_id,
    )
    return dict(result)


__all__ = [
    "brain_blackboard_read_executor",
    "brain_blackboard_write_executor",
    "brain_kg_query_executor",
    "brain_memory_read_executor",
    "brain_memory_write_executor",
    "brain_search_executor",
    "brain_synapse_query_executor",
    "brain_synapse_record_executor",
    "brain_synapse_update_q_executor",
    "brain_upsert_executor",
]

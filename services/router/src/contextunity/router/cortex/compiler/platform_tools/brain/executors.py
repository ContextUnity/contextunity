"""Executor functions for Brain platform tools."""

from uuid import UUID

from contextunity.core.cell_edges import CELL_EDGE_MAX_ENTRYPOINTS, TraverseCellGraphInput
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.types import (
    ContextUnitPayload,
    JsonDict,
    is_json_dict,
    is_json_value,
    is_object_sequence,
)

from contextunity.router.core.conversation_history import append_router_conversation_record
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.memory.auto_extract_runtime import AutoExtractRuntimePorts
from contextunity.router.cortex.types import GraphState

from ..helpers.base import resolve_tenant_and_token
from ..helpers.contracts import PlatformResult
from ..helpers.state import get_last_message_text
from .client import get_brain_client
from .read_engram import brain_get_engram_executor
from .read_memory import brain_memory_read_executor
from .read_search import brain_search_executor
from .read_synapse import brain_synapse_query_executor
from .schemas import (
    BrainBlackboardReadConfig,
    BrainBlackboardWriteConfig,
    BrainMemoryWriteConfig,
    BrainSynapseRecordConfig,
    BrainSynapseUpdateQConfig,
    BrainTraverseCellGraphConfig,
    BrainUpsertConfig,
)

_get_brain_client = get_brain_client


def _synapse_q_update_requested(config: BrainSynapseUpdateQConfig) -> bool:
    return (
        config.q_action is not None
        or config.q_hypothesis is not None
        or config.q_relevance is not None
    )


async def brain_memory_write_executor(
    state: GraphState,
    config: BrainMemoryWriteConfig,
    *,
    auto_extract_ports: AutoExtractRuntimePorts | None = None,
) -> PlatformResult:
    """Write conversation history memory."""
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

    conversation_record_ref = await append_router_conversation_record(
        client,
        tenant_id=tenant_id,
        user_id=user_id,
        content=content,
        session_id=session_id,
        graph_run_id=state.get("trace_id"),
    )

    from contextunity.router.cortex.memory.auto_extract import maybe_schedule_auto_extract

    maybe_schedule_auto_extract(
        state=state,
        conversation_record_ref=conversation_record_ref,
        ports=auto_extract_ports,
    )

    return {
        "success": True,
        "conversation_record_id": str(conversation_record_ref.record_id),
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


async def brain_traverse_cell_graph_executor(
    state: GraphState, config: BrainTraverseCellGraphConfig
) -> PlatformResult:
    """Traverse authorized CellEdge topology through the canonical Brain SDK."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_traverse_cell_graph")
    raw_entrypoints = read_state_input(state, config.entrypoint_state_key)
    if not is_object_sequence(raw_entrypoints):
        raise PlatformServiceError(
            message=(
                "brain_traverse_cell_graph requires a sequence of Cell UUIDs at "
                f"state key {config.entrypoint_state_key!r}"
            ),
            service_name="brain",
        )
    if len(raw_entrypoints) > CELL_EDGE_MAX_ENTRYPOINTS:
        raise PlatformServiceError(
            message="brain_traverse_cell_graph entrypoints exceed the canonical bound",
            service_name="brain",
        )
    entrypoint_ids: list[UUID] = []
    for raw_entrypoint in raw_entrypoints:
        if not isinstance(raw_entrypoint, str):
            raise PlatformServiceError(
                message="brain_traverse_cell_graph entrypoints must be UUID strings",
                service_name="brain",
            )
        try:
            entrypoint_ids.append(UUID(raw_entrypoint))
        except ValueError as error:
            raise PlatformServiceError(
                message="brain_traverse_cell_graph entrypoints must be valid UUIDs",
                service_name="brain",
            ) from error

    try:
        request = TraverseCellGraphInput(
            tenant_id=tenant_id,
            entrypoint_ids=tuple(entrypoint_ids),
            relations=config.relations,
            scope=config.to_search_scope(),
            max_hops=config.max_hops,
            limit=config.limit,
        )
    except ValueError as error:
        raise PlatformServiceError(
            message="brain_traverse_cell_graph input is invalid",
            service_name="brain",
        ) from error

    traversal = await _get_brain_client(tenant_id, access_token).traverse_cell_graph(request)
    return traversal.model_dump(mode="json")


async def brain_upsert_executor(state: GraphState, config: BrainUpsertConfig) -> PlatformResult:
    """Upsert a document into Brain."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_upsert")

    final = state.get("final_output")
    content = str(final) if final else ""

    client = _get_brain_client(tenant_id, access_token)

    upsert_metadata: JsonDict | None = None
    if config.metadata_schema is not None and is_json_dict(config.metadata_schema):
        upsert_metadata = dict(config.metadata_schema)

    result = await client.upsert_cell(
        cell_kind="document",
        tenant_id=tenant_id,
        content=content,
        source_type="manual",
        metadata=upsert_metadata,
    )

    return {"success": True, "result": result}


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
    "brain_traverse_cell_graph_executor",
    "brain_memory_read_executor",
    "brain_get_engram_executor",
    "brain_memory_write_executor",
    "brain_search_executor",
    "brain_synapse_query_executor",
    "brain_synapse_record_executor",
    "brain_synapse_update_q_executor",
    "brain_upsert_executor",
]

"""In-process Router synapse platform tools: make_platform_node to grpc.aio Brain."""

from __future__ import annotations

from typing import Protocol

import pytest
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.sdk.payload import get_bool, get_dict, get_dict_list, get_float, get_str
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonValue, is_object_dict
from contextunity.router.cortex.compiler.memory_injection import inject_synapse_query_nodes
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.events import BrainEvent
from contextunity.router.cortex.types.state import is_graph_state
from langchain_core.runnables import RunnableConfig, RunnableLambda

pytestmark = pytest.mark.inproc

_EMPTY_MANIFEST: ProjectManifest = {}
_EMPTY_CONFIG: RunnableConfig = {}
_EMPTY_CTX: dict[str, JsonValue] = {}


class _QueryCommandCounts(Protocol):
    query_synapses: int


def _bind_inproc_brain_client(brain_grpc_addr: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point platform tools at the in-proc Brain through public core config only.

    ``get_brain_client`` constructs ``BrainClient()`` with no explicit host, so
    the SDK reads ``get_core_config().brain_url`` and ``resolve_service_endpoint``.
    That resolver ignores a configured host that still equals the compiled
    default ``localhost:50051``. Reload the singleton from ``CU_BRAIN_GRPC_URL``
    so production clients dial the in-proc ``127.0.0.1:<ephemeral>`` address.
    """
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    reset_core_config()
    config = get_core_config()
    monkeypatch.setattr(config, "brain_url", brain_grpc_addr)
    monkeypatch.setattr(config, "shield_url", "")
    monkeypatch.setattr(config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(config.security, "project_secret", "")


def _query_node_spec(
    *,
    action_type: str | None = None,
    min_q: float = 0.0,
    limit: int = 10,
    state_output_key: str = "final_output",
) -> CompilerNodeSpec:
    tool_config: dict[str, JsonValue] = {"min_q": min_q, "limit": limit}
    if action_type is not None:
        tool_config["action_type"] = action_type
    return {
        "name": "synapse_query",
        "tool_binding": "platform:brain_synapse_query",
        "tool_name": "brain_synapse_query",
        "tool_kind": "platform",
        "config": {
            "state_output_key": state_output_key,
            "tool_config": tool_config,
        },
        "meta": {"source": "platform_registry", "tool_kind": "platform"},
    }


def _record_node_spec(*, action_type: str = "tool_call", state_input_key: str | None = None) -> CompilerNodeSpec:
    tool_config: dict[str, JsonValue] = {"action_type": action_type}
    if state_input_key is not None:
        tool_config["state_input_key"] = state_input_key
    return {
        "name": "synapse_record",
        "tool_binding": "platform:brain_synapse_record",
        "tool_name": "brain_synapse_record",
        "tool_kind": "platform",
        "config": {"tool_config": tool_config},
        "meta": {"source": "platform_registry", "tool_kind": "platform"},
    }


def _update_q_node_spec(*, q_action: float) -> CompilerNodeSpec:
    return {
        "name": "synapse_update_q",
        "tool_binding": "platform:brain_synapse_update_q",
        "tool_name": "brain_synapse_update_q",
        "tool_kind": "platform",
        "config": {"tool_config": {"q_action": q_action}},
        "meta": {"source": "platform_registry", "tool_kind": "platform"},
    }


def _memory_read_node_spec() -> CompilerNodeSpec:
    return {
        "name": "memory_read",
        "tool_binding": "platform:brain_memory_read",
        "tool_name": "brain_memory_read",
        "tool_kind": "platform",
        "config": {"tool_config": {}},
        "meta": {"source": "platform_registry", "tool_kind": "platform"},
    }


def _tool_state(*, token: ContextToken) -> dict[str, object]:
    return {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": token,
        "metadata": {"project_id": "test_project", "agent_id": "agent-synapse-test"},
        "final_output": {"decision": "approved", "confidence": 0.9},
        "_last_node": "worker",
    }


@pytest.mark.asyncio
async def test_record_then_query_roundtrip(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    state = _tool_state(token=memory_token)
    assert is_graph_state(state)
    record_update = await make_platform_node(_record_node_spec(), _EMPTY_MANIFEST)(state, _EMPTY_CONFIG)
    assert is_object_dict(record_update)
    recorded = get_dict(record_update, "final_output")
    synapse_id = get_str(recorded, "id")
    assert synapse_id
    assert get_str(recorded, "action_type") == "tool_call"
    query_update = await make_platform_node(_query_node_spec(min_q=0.0, limit=10), _EMPTY_MANIFEST)(
        state, _EMPTY_CONFIG
    )
    assert is_object_dict(query_update)
    result = get_dict(query_update, "final_output")
    assert get_bool(result, "cache_hit") is False
    synapse_ids = {get_str(row, "id") for row in get_dict_list(result, "synapses")}
    assert synapse_id in synapse_ids


@pytest.mark.asyncio
async def test_synapse_query_cache_hits_within_one_run(
    brain_grpc_addr: str,
    brain_grpc_command_counts: _QueryCommandCounts,
    memory_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    state: dict[str, object] = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }
    assert is_graph_state(state)
    query_node = make_platform_node(_query_node_spec(min_q=0.0, limit=5, state_output_key="dynamic"), _EMPTY_MANIFEST)
    events: list[BrainEvent] = []
    updates: list[object] = []

    async def invoke(input_state: object) -> object:
        assert is_graph_state(input_state)
        update = await query_node(input_state, _EMPTY_CONFIG)
        updates.append(update)
        return update

    async for event in RunnableLambda(invoke).astream_events(state, version="v2"):
        if event["event"] == "on_custom_event" and event["name"] == "brain_event":
            data = event["data"]
            if is_object_dict(data):
                brain_event = data.get("event")
                if isinstance(brain_event, BrainEvent):
                    events.append(brain_event)
    assert len(events) == 1
    assert brain_grpc_command_counts.query_synapses == 1
    assert is_object_dict(updates[0])
    first_update = updates[0]
    assert get_bool(get_dict(first_update, "dynamic"), "cache_hit") is False
    state_after_first = {**state, "dynamic": first_update["dynamic"]}
    assert is_graph_state(state_after_first)
    async for event in RunnableLambda(invoke).astream_events(state_after_first, version="v2"):
        if event["event"] == "on_custom_event" and event["name"] == "brain_event":
            data = event["data"]
            if is_object_dict(data):
                brain_event = data.get("event")
                if isinstance(brain_event, BrainEvent):
                    events.append(brain_event)
    assert len(events) == 2
    assert brain_grpc_command_counts.query_synapses == 1
    assert is_object_dict(updates[1])
    second_update = updates[1]
    assert get_bool(get_dict(second_update, "dynamic"), "cache_hit") is True


@pytest.mark.asyncio
async def test_synapse_query_different_filters_do_not_share_cache(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    state = _tool_state(token=memory_token)
    assert is_graph_state(state)
    for action_type in ("tool_call", "plan"):
        update = await make_platform_node(_record_node_spec(action_type=action_type), _EMPTY_MANIFEST)(
            state, _EMPTY_CONFIG
        )
        assert is_object_dict(update)

    first_node = make_platform_node(
        _query_node_spec(action_type="tool_call", state_output_key="dynamic"), _EMPTY_MANIFEST
    )
    first_update = await first_node(state, _EMPTY_CONFIG)
    assert is_object_dict(first_update)
    first_result = get_dict(first_update, "dynamic")
    assert get_bool(first_result, "cache_hit") is False
    state_with_cache = {**state, "dynamic": first_result}
    assert is_graph_state(state_with_cache)

    second_node = make_platform_node(_query_node_spec(action_type="plan", state_output_key="dynamic"), _EMPTY_MANIFEST)
    second_update = await second_node(state_with_cache, _EMPTY_CONFIG)
    assert is_object_dict(second_update)
    second_result = get_dict(second_update, "dynamic")
    assert get_bool(second_result, "cache_hit") is False
    assert len(get_dict_list(second_result, "synapses")) == 1


@pytest.mark.asyncio
async def test_record_reads_configured_state_input_key(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    state = {**_tool_state(token=memory_token), "dynamic": {"verdict": {"approved": True}}}
    assert is_graph_state(state)
    record_update = await make_platform_node(_record_node_spec(state_input_key="verdict"), _EMPTY_MANIFEST)(
        state, _EMPTY_CONFIG
    )
    assert is_object_dict(record_update)
    record_id = get_str(get_dict(record_update, "final_output"), "id")
    query_update = await make_platform_node(_query_node_spec(), _EMPTY_MANIFEST)(state, _EMPTY_CONFIG)
    assert is_object_dict(query_update)
    records = get_dict_list(get_dict(query_update, "final_output"), "synapses")
    recorded = next(record for record in records if get_str(record, "id") == record_id)
    assert get_dict(recorded, "action_data") == {"approved": True}


@pytest.mark.asyncio
async def test_multi_node_graph_run_makes_one_synapse_call_not_n(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    node_config: dict[str, object] = {
        "synapse_lookup": True,
        "synapse_min_q": 0.0,
        "synapse_limit": 5,
    }
    nodes: list[CompilerNodeSpec] = [
        {"name": "planner", "type": "llm", "config": node_config},
        {"name": "worker", "type": "llm", "config": node_config},
        {"name": "terminal", "type": "llm", "config": node_config},
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "planner"},
        {"from_node": "planner", "to_node": "worker"},
        {"from_node": "worker", "to_node": "terminal"},
        {"from_node": "terminal", "to_node": "__end__"},
    ]
    new_nodes, _ = inject_synapse_query_nodes(nodes, edges, _EMPTY_MANIFEST, synapse_lookup_enabled=True)
    query_specs: list[CompilerNodeSpec] = []
    for spec in new_nodes:
        name = spec.get("name")
        if isinstance(name, str) and name.endswith("_synapse_query"):
            query_specs.append(spec)
    assert len(query_specs) == 3
    state: dict[str, object] = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }
    assert is_graph_state(state)
    cache_hits: list[bool] = []
    for spec in query_specs:
        query_node = make_platform_node(spec, _EMPTY_MANIFEST)
        update = await query_node(state, _EMPTY_CONFIG)
        assert is_object_dict(update)
        dynamic = get_dict(update, "dynamic")
        cache_hits.append(get_bool(dynamic, "cache_hit"))
        state = {**state, "dynamic": dynamic}
        assert is_graph_state(state)
    assert cache_hits == [False, True, True]


@pytest.mark.asyncio
async def test_update_q_changes_recorded_synapse(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    state: dict[str, object] = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
        "final_output": {"outcome": "success"},
    }
    assert is_graph_state(state)
    record_update = await make_platform_node(_record_node_spec(action_type="plan"), _EMPTY_MANIFEST)(
        state, _EMPTY_CONFIG
    )
    assert is_object_dict(record_update)
    synapse_id = get_str(get_dict(record_update, "final_output"), "id")
    state_with_id = {**state, "dynamic": {"synapse_id": synapse_id, "review_id": "review-1"}}
    assert is_graph_state(state_with_id)
    update_result = await make_platform_node(_update_q_node_spec(q_action=0.95), _EMPTY_MANIFEST)(
        state_with_id, _EMPTY_CONFIG
    )
    assert is_object_dict(update_result)
    updated = get_dict(update_result, "final_output")
    assert get_str(updated, "id") == synapse_id
    assert get_float(updated, "q_action") == 0.95


@pytest.mark.asyncio
async def test_update_q_requires_synapse_id_and_reward_provenance(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    update_node = make_platform_node(_update_q_node_spec(q_action=0.95), _EMPTY_MANIFEST)
    state = _tool_state(token=memory_token)
    assert is_graph_state(state)
    with pytest.raises(PlatformServiceError, match="requires a synapse id"):
        await update_node(state, _EMPTY_CONFIG)

    recorded = await make_platform_node(_record_node_spec(), _EMPTY_MANIFEST)(state, _EMPTY_CONFIG)
    assert is_object_dict(recorded)
    synapse_id = get_str(get_dict(recorded, "final_output"), "id")
    state_without_provenance = {**state, "dynamic": {"synapse_id": synapse_id}}
    assert is_graph_state(state_without_provenance)
    with pytest.raises(PlatformServiceError, match="require review_id or event_id"):
        await update_node(state_without_provenance, _EMPTY_CONFIG)


@pytest.mark.asyncio
async def test_compiled_node_emits_success_and_outage_events(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    query_node = make_platform_node(_query_node_spec(), _EMPTY_MANIFEST)
    state = _tool_state(token=memory_token)
    assert is_graph_state(state)
    events: list[BrainEvent] = []

    async def invoke(_: object) -> object:
        return await query_node(state, _EMPTY_CONFIG)

    async for event in RunnableLambda(invoke).astream_events({}, version="v2"):
        if event["event"] == "on_custom_event" and event["name"] == "brain_event":
            data = event["data"]
            if is_object_dict(data):
                brain_event = data.get("event")
                if isinstance(brain_event, BrainEvent):
                    events.append(brain_event)
    assert len(events) == 1
    assert is_object_dict(events[0].data)
    assert events[0].data["status"] == "ok"

    monkeypatch.setattr(get_core_config(), "brain_url", "127.0.0.1:1")
    with pytest.raises(PlatformServiceError):
        async for event in RunnableLambda(invoke).astream_events({}, version="v2"):
            if event["event"] == "on_custom_event" and event["name"] == "brain_event":
                data = event["data"]
                if is_object_dict(data):
                    brain_event = data.get("event")
                    if isinstance(brain_event, BrainEvent):
                        events.append(brain_event)
    assert len(events) == 2
    assert is_object_dict(events[1].data)
    assert events[1].data["status"] == "error"


@pytest.mark.asyncio
async def test_compiled_memory_read_fails_closed_when_brain_is_unavailable(
    brain_grpc_addr: str, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    memory_read = make_platform_node(_memory_read_node_spec(), _EMPTY_MANIFEST)
    memory_token = token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("brain:read", "memory:read"),
        allowed_tenants=("tenant-a",),
        user_id="memory-reader",
        ttl_s=3600.0,
    )
    state = _tool_state(token=memory_token)
    assert is_graph_state(state)
    state_before = dict(state)
    events: list[BrainEvent] = []

    async def invoke(_: object) -> object:
        return await memory_read(state, _EMPTY_CONFIG)

    monkeypatch.setattr(get_core_config(), "brain_url", "127.0.0.1:1")
    with pytest.raises(PlatformServiceError):
        async for event in RunnableLambda(invoke).astream_events({}, version="v2"):
            if event["event"] == "on_custom_event" and event["name"] == "brain_event":
                data = event["data"]
                if is_object_dict(data):
                    brain_event = data.get("event")
                    if isinstance(brain_event, BrainEvent):
                        events.append(brain_event)
    assert state == state_before
    assert len(events) == 1
    assert is_object_dict(events[0].data)
    assert events[0].data["status"] == "error"


@pytest.mark.asyncio
async def test_record_rejects_query_only_scope(
    brain_grpc_addr: str, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bind_inproc_brain_client(brain_grpc_addr, monkeypatch)
    read_only_token = token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("memory:read",),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )
    state: dict[str, object] = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": read_only_token,
        "metadata": {"project_id": "test_project"},
        "final_output": {"data": 1},
    }
    assert is_graph_state(state)
    record_node = make_platform_node(_record_node_spec(), _EMPTY_MANIFEST)
    with pytest.raises(SecurityError, match="memory:write"):
        await record_node(state, _EMPTY_CONFIG)

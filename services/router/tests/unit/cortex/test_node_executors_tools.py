from __future__ import annotations

import asyncio
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.streaming.delivery import (
    AcceptedAck,
    DeliveryRequest,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict, is_object_dict
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.core.exceptions import RouterGraphBuilderError, RouterToolTimeout
from contextunity.router.cortex.compiler.node_executors.federated import make_federated_node
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.platform_registry import platform_registry
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, coerce_compiler_node_spec
from contextunity.router.cortex.events import BrainEvent
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.service.stream_executors import get_stream_executor_manager

_OBSERVED_TOOL = "router_observed_node_executor"
observed_tool_calls: list[GraphState] = []


class ObservedToolConfig(BaseModel):
    """Schema used by the public platform-registry seam."""

    request_id: str


def make_graph_state(
    *, token: ContextToken | None = None, dynamic: dict[str, object] | None = None
) -> GraphState:
    """Construct the public graph-state payload used by node executors."""
    payload: dict[str, object] = {
        "tenant_id": "test_tenant",
        "messages": [],
        "metadata": {
            "project_id": "test_project",
            "project_config": {"project_id": "test_project"},
        },
        "dynamic": dynamic or {},
    }
    if token is not None:
        payload["__token__"] = token
    return require_graph_state(payload)


def tool_token(*permissions: str) -> ContextToken:
    """Create a scoped token through its public constructor."""
    return ContextToken(
        token_id="test-executor",
        user_id="test-user",
        allowed_tenants=("test_tenant",),
        permissions=permissions,
    )


def delivery_token() -> ContextToken:
    """Create a project-bound identity accepted by the stream delivery boundary."""
    return ContextToken(
        token_id="stream-delivery-test",
        user_id="test-user",
        project_binding=ProjectBound("test_project"),
        allowed_tenants=("test_tenant",),
        permissions=("stream:executor",),
    )


async def complete_external_delivery(
    queue: asyncio.Queue[ContextUnitPayload | None],
    instance_id: UUID,
) -> None:
    """Model the external stream provider after a real manager sends its request."""
    payload = await queue.get()
    assert payload is not None
    message = parse_delivery_message(payload)
    assert isinstance(message, DeliveryRequest)
    manager = get_stream_executor_manager()
    manager.resolve_ack(
        "test_project",
        AcceptedAck(
            delivery_id=message.delivery_id,
            operation_id=message.operation_id,
            idempotency_key=message.idempotency_key,
            executor_instance_id=instance_id,
        ),
    )
    result: JsonDict = {"fetched": 123}
    manager.resolve_receipt(
        "test_project",
        FinalDeliveryReceipt.model_validate(
            {
                "delivery_id": message.delivery_id,
                "operation_id": message.operation_id,
                "idempotency_key": message.idempotency_key,
                "executor_instance_id": instance_id,
                "effect_state": "committed",
                "replay_safe": False,
                "result_digest": sha256(json_dumps(result, sort_keys=True).encode()).hexdigest(),
                "outcome": "result",
                "result": result,
            }
        ),
    )


async def observed_tool_executor(state: GraphState, config: BaseModel) -> dict[str, object]:
    """Return an observable result or project a platform outage."""
    _ = config
    observed_tool_calls.append(state)
    if state["dynamic"].get("fail") is True:
        raise PlatformServiceError(message="service down", tool_binding=_OBSERVED_TOOL)
    return {"results": [], "state_id": id(state)}


async def ensure_observed_tool() -> None:
    """Initialize production registrations, then add one public test tool."""
    if platform_registry.has(_OBSERVED_TOOL):
        return
    initializer = make_platform_node(
        {"name": "initialize_registry", "tool_binding": "brain_blackboard_write", "config": {}}, {}
    )
    with pytest.raises(PlatformServiceError, match="Context token missing"):
        await initializer(make_graph_state(), {})
    platform_registry.register(
        binding=_OBSERVED_TOOL,
        executor=observed_tool_executor,
        config_schema=ObservedToolConfig,
        required_scopes=["router:read"],
        effect_policy="read_only",
    )


def observed_node_spec(
    *, output_mode: str = "wrapped", tool_config: JsonDict | None = None
) -> CompilerNodeSpec:
    """Return the single tool table shared by platform-node coverage."""
    return coerce_compiler_node_spec(
        {
            "name": "search_router",
            "type": "tool",
            "tool_binding": _OBSERVED_TOOL,
            "tool_name": _OBSERVED_TOOL,
            "tool_kind": "platform",
            "meta": {
                "handler": "observed_tool_executor",
                "source": "public_registry",
                "toolkit": "RouterBuiltin",
            },
            "config": {
                "output_mode": output_mode,
                "tool_config": tool_config
                if tool_config is not None
                else {"request_id": "request-1"},
            },
        }
    )


async def observe_platform_node(
    node_spec: CompilerNodeSpec,
    state: GraphState,
) -> tuple[list[BrainEvent], object]:
    """Observe executor telemetry through the public RunnableLambda event stream."""
    observed: list[BrainEvent] = []
    result: object = None
    executor = make_platform_node(node_spec, {})

    async def invoke(_: object) -> object:
        return await executor(state, {})

    async for event in RunnableLambda(invoke).astream_events({}, version="v2"):
        if event["event"] == "on_custom_event" and event["name"] == "brain_event":
            data = event["data"]
            if is_object_dict(data):
                brain_event = data.get("event")
                if isinstance(brain_event, BrainEvent):
                    observed.append(brain_event)
        if event["event"] == "on_chain_end" and event["name"] == "invoke":
            data = event["data"]
            if is_object_dict(data):
                result = data.get("output")
    return observed, result


@pytest.mark.asyncio
async def test_federated_node_executor() -> None:
    manager = get_stream_executor_manager()
    queue: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("test_project", instance_id, ["user_custom_tool"], queue)
    node_spec: JsonDict = {
        "name": "fetch_custom_data",
        "type": "tool",
        "tool_binding": "federated:user_custom_tool",
        "config": {"timeout": 1, "state_input_key": "dynamic", "state_output_key": "products"},
    }

    token_ref = set_current_access_token(delivery_token())
    provider = asyncio.create_task(complete_external_delivery(queue, instance_id))
    try:
        result = await make_federated_node(coerce_compiler_node_spec(node_spec), {})(
            make_graph_state(token=tool_token("tool:*"), dynamic={"query": "find things"}), {}
        )
        await provider
    finally:
        reset_current_access_token(token_ref)
        assert manager.unregister("test_project", queue)

    output = result["products"]
    assert is_object_dict(output)
    assert output["__untrusted__"] is True
    assert output["__source__"] == "federated:user_custom_tool"
    assert output["fetched"] == 123


@pytest.mark.asyncio
async def test_federated_node_timeout() -> None:
    manager = get_stream_executor_manager()
    queue: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
    manager.register("test_project", uuid4(), ["slow_action"], queue)
    node_spec: JsonDict = {
        "name": "slow_tool",
        "type": "tool",
        "tool_binding": "federated:slow_action",
        "config": {"timeout": 1},
    }

    token_ref = set_current_access_token(delivery_token())
    try:
        with pytest.raises(RouterToolTimeout) as exc:
            await make_federated_node(coerce_compiler_node_spec(node_spec), {})(
                make_graph_state(token=tool_token("tool:*")), {}
            )
    finally:
        reset_current_access_token(token_ref)
        assert manager.unregister("test_project", queue)

    assert exc.value.details["node_name"] == "slow_tool"
    assert exc.value.details["tool_binding"] == "federated:slow_action"


@pytest.mark.asyncio
async def test_platform_node_executor() -> None:
    await ensure_observed_tool()
    executor = make_platform_node(observed_node_spec(), {})

    with pytest.raises(SecurityError, match="router:read"):
        await executor(make_graph_state(token=tool_token("tool:*")), {})


@pytest.mark.asyncio
async def test_federated_node_rejects_missing_token_before_stream_delivery() -> None:
    node_spec: JsonDict = {
        "name": "token_required",
        "type": "tool",
        "tool_binding": "federated:user_custom_tool",
        "config": {"timeout": 1},
    }

    with pytest.raises(RouterGraphBuilderError, match="Context token missing"):
        await make_federated_node(coerce_compiler_node_spec(node_spec), {})(make_graph_state(), {})


@pytest.mark.asyncio
async def test_platform_node_rejects_malformed_tool_config_before_execution() -> None:
    await ensure_observed_tool()
    observed_tool_calls.clear()

    with pytest.raises(PlatformServiceError, match="config validation failed"):
        await make_platform_node(observed_node_spec(tool_config={}), {})(
            make_graph_state(token=tool_token("router:read")), {}
        )

    assert observed_tool_calls == []


@pytest.mark.asyncio
async def test_federated_node_non_timeout_error() -> None:
    node_spec: JsonDict = {
        "name": "broken_tool",
        "type": "tool",
        "tool_binding": "federated:broken_action",
        "config": {"timeout": 1},
    }

    token_ref = set_current_access_token(delivery_token())
    try:
        with pytest.raises(PlatformServiceError) as exc:
            await make_federated_node(coerce_compiler_node_spec(node_spec), {})(
                make_graph_state(token=tool_token("tool:*")), {}
            )
    finally:
        reset_current_access_token(token_ref)

    assert exc.value.details["node_name"] == "broken_tool"
    assert not isinstance(exc.value, RouterToolTimeout)


@pytest.mark.asyncio
async def test_platform_executor_emits_tool_result_ok_event() -> None:
    await ensure_observed_tool()
    events, result = await observe_platform_node(
        observed_node_spec(), make_graph_state(token=tool_token("router:read"))
    )

    assert is_object_dict(result)
    assert is_object_dict(result["final_output"])
    assert result["final_output"]["results"] == []
    assert len(events) == 1
    assert events[0].node == "search_router"
    assert is_object_dict(events[0].data)
    assert events[0].data.get("status") == "ok"
    assert events[0].data.get("tool_binding") == _OBSERVED_TOOL
    assert events[0].data.get("handler") == _OBSERVED_TOOL
    assert events[0].data.get("source") == "public_registry"
    assert events[0].data.get("toolkit") == "RouterBuiltin"
    _, direct_result = await observe_platform_node(
        observed_node_spec(output_mode="direct"), make_graph_state(token=tool_token("router:read"))
    )
    assert is_object_dict(direct_result)
    assert direct_result["results"] == []
    assert direct_result["_last_node"] == "search_router"


@pytest.mark.asyncio
async def test_platform_executor_emits_tool_error_on_failure() -> None:
    await ensure_observed_tool()
    executor = make_platform_node(observed_node_spec(), {})
    events: list[BrainEvent] = []

    async def invoke(_: object) -> object:
        return await executor(
            make_graph_state(token=tool_token("router:read"), dynamic={"fail": True}), {}
        )

    with pytest.raises(PlatformServiceError):
        async for event in RunnableLambda(invoke).astream_events({}, version="v2"):
            if event["event"] == "on_custom_event" and event["name"] == "brain_event":
                data = event["data"]
                if is_object_dict(data):
                    brain_event = data.get("event")
                    if isinstance(brain_event, BrainEvent):
                        events.append(brain_event)

    assert len(events) == 1
    assert events[0].node == "search_router"
    assert is_object_dict(events[0].data)
    assert events[0].data.get("status") == "error"
    assert events[0].data.get("error") == {
        "code": "platform_service_error",
        "message": "A platform service error occurred.",
        "retryable": False,
    }


pytestmark = pytest.mark.ordinary

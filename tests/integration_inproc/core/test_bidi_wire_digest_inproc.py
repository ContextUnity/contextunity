"""Wire-image digest and effect integrity through the real Router executor RPC."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass, field
from hashlib import sha256
from uuid import uuid4

import pytest
from contextunity.core import ContextUnit, TokenBuilder, contextunit_pb2
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.clients.router.async_client import RouterClient
from contextunity.core.sdk.payload import wire_payload_from_field
from contextunity.core.sdk.streaming.bidi import (
    AsyncCancellableStream,
    FederatedToolCallContext,
    StreamLoopControl,
    run_async_stream_loop,
)
from contextunity.core.sdk.streaming.delivery import (
    DeliveryRequest,
    ExecutorRegistered,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.observability.tool_effects import ToolAdapterTerminalError
from contextunity.router.service.stream_executors import (
    StreamExecutorManager,
    get_stream_executor_manager,
)

from tests.integration_inproc.router.harness import RouterHarness
from tests.integration_inproc.test_stream_executor_inproc import (
    AuthenticatedExecutorReadyStream,
)
from tests.integration_inproc.test_stream_executor_inproc import (
    authenticated_registered_executor_ready as authenticated_registered_executor_ready,
)
from tests.integration_inproc.test_stream_executor_inproc import (
    stream_router as stream_router,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc, pytest.mark.asyncio]

_PROJECT = "test-project"
_TENANT = "stream-fixture-tenant"
_TOOL = "stream-read"


@dataclass
class _ExecutorProbe:
    manager: StreamExecutorManager
    result: ContextUnitPayload = field(default_factory=lambda: {"status": "ok"})
    effects: list[tuple[str, ContextUnitPayload, FederatedToolCallContext]] = field(default_factory=list)

    def handle(
        self, tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext
    ) -> ContextUnitPayload:
        self.effects.append((tool_name, copy.deepcopy(args), auth_ctx))
        return self.result


@pytest.fixture
def router_grpc_addr(stream_router: RouterHarness) -> str:
    """Point this module at the Router where the ready fixture registered its tools."""
    return stream_router.address


@pytest.fixture
async def wire_executor(
    router_grpc_addr: str,
    authenticated_registered_executor_ready: AuthenticatedExecutorReadyStream,
    token_builder: TokenBuilder,
) -> AsyncIterator[_ExecutorProbe]:
    """Run the SDK executor against the shared production Router server fixture."""
    ready = authenticated_registered_executor_ready
    manager = get_stream_executor_manager()
    probe = _ExecutorProbe(manager)
    caller = token_builder.mint_root(
        user_ctx={},
        permissions=("stream:executor",),
        project_binding=ProjectBound(_PROJECT),
        allowed_tenants=(_TENANT,),
        user_id="wire-digest-caller",
        ttl_s=3600.0,
    )
    token_ref = set_current_access_token(caller)
    control = StreamLoopControl()
    async with RouterClient(host=router_grpc_addr, token=caller) as client:

        def open_stream(requests: AsyncIterator[contextunit_pb2.ContextUnit]) -> AsyncCancellableStream:
            return client.tool_executor_stream(requests, metadata=ready.metadata)

        task = asyncio.create_task(
            run_async_stream_loop(
                open_stream,
                _PROJECT,
                [_TOOL],
                probe.handle,
                allowed_tenants=(_TENANT,),
                control=control,
            )
        )
        try:
            async with asyncio.timeout(5):
                while not manager.is_available(_PROJECT, _TOOL):
                    await asyncio.sleep(0.01)
            yield probe
        finally:
            control.cancel()
            with suppress(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=5)
            await manager.drain_all()
            reset_current_access_token(token_ref)
    assert not manager.is_available(_PROJECT, _TOOL)


@pytest.mark.parametrize(
    ("args", "result", "expected"),
    [
        pytest.param({"value": "one"}, {"status": "ok"}, {"status": "ok"}, id="nonnumeric-control"),
        pytest.param({"count": 1}, {"status": "ok"}, {"status": "ok"}, id="integer-arguments"),
        pytest.param({"value": "one"}, {"updated": 1}, {"updated": 1.0}, id="integer-result"),
        pytest.param(
            {"nested": {"count": 2, "ids": [1, 3]}, "enabled": True, "empty": None},
            {"updated": 2, "nested": {"ids": [1, 3], "ratio": 0.25}},
            {"updated": 2.0, "nested": {"ids": [1.0, 3.0], "ratio": 0.25}},
            id="nested-integers-both-producers",
        ),
        pytest.param({"edge": 2**53}, {"edge": -(2**53)}, {"edge": float(-(2**53))}, id="safe-integer-edges"),
        pytest.param(
            {"zero": -0.0}, {"zero": -0.0, "flag": False}, {"zero": -0.0, "flag": False}, id="negative-zero-and-bool"
        ),
    ],
)
async def test_wire_digest_exchange_preserves_one_effect_and_reuses_receipt(
    wire_executor: _ExecutorProbe,
    args: dict[str, object],
    result: ContextUnitPayload,
    expected: JsonDict,
) -> None:
    """Both producer digests match decoded Struct values and duplicate effects stay cached."""
    wire_executor.result = result
    original_args = copy.deepcopy(args)
    original_result = copy.deepcopy(result)
    operation = uuid4()
    stable_key = uuid4()
    first = await wire_executor.manager.execute(
        _PROJECT, _TOOL, args, timeout=2, operation_id=operation, idempotency_key=stable_key
    )
    second = await wire_executor.manager.execute(
        _PROJECT, _TOOL, args, timeout=2, operation_id=operation, idempotency_key=stable_key
    )
    assert first.result == second.result == expected
    assert first.effect_or_result_hash == sha256(json_dumps(expected, sort_keys=True).encode("utf-8")).hexdigest()
    assert second.effect_or_result_hash == first.effect_or_result_hash
    assert first.operation_id == second.operation_id == operation
    assert first.idempotency_key == second.idempotency_key == stable_key
    assert first.effect_state == second.effect_state == "committed"
    assert first.replay_safe is second.replay_safe is False
    assert len(wire_executor.effects) == 1
    tool, received_args, identity = wire_executor.effects[0]
    assert tool == _TOOL
    assert received_args == args
    assert identity.project_id == _PROJECT
    assert identity.caller_tenant == _TENANT
    assert identity.user_id == "wire-digest-caller"
    assert args == original_args
    assert result == original_result
    executor = wire_executor.manager.get_executor(_PROJECT)
    assert executor is not None
    assert not executor.pending


@pytest.mark.parametrize("invalid", [2**53 + 1, -(2**53) - 1, float("nan"), float("inf"), float("-inf")])
async def test_invalid_numeric_arguments_fail_before_effect(
    wire_executor: _ExecutorProbe, invalid: int | float
) -> None:
    with pytest.raises(ValueError):
        _ = await wire_executor.manager.execute(_PROJECT, _TOOL, {"nested": {"value": invalid}}, timeout=2)
    assert wire_executor.effects == []
    executor = wire_executor.manager.get_executor(_PROJECT)
    assert executor is not None
    assert not executor.pending


@pytest.mark.parametrize("invalid", [2**53 + 1, -(2**53) - 1, float("nan"), float("inf"), float("-inf")])
async def test_invalid_numeric_result_preserves_unknown_effect_and_cached_error(
    wire_executor: _ExecutorProbe, invalid: int | float
) -> None:
    wire_executor.result = {"nested": {"value": invalid}}
    operation = uuid4()
    key = uuid4()
    receipts: list[ToolAdapterTerminalError] = []
    for _ in range(2):
        with pytest.raises(ToolAdapterTerminalError) as failure:
            _ = await wire_executor.manager.execute(
                _PROJECT, _TOOL, {"value": "one"}, timeout=2, operation_id=operation, idempotency_key=key
            )
        receipts.append(failure.value)
    assert len(wire_executor.effects) == 1
    for failure in receipts:
        assert failure.evidence.effect_state == "unknown"
        assert failure.evidence.replay_safe is False


@pytest.mark.parametrize("mutation", ["changed-result", "pre-wire-numeric-digest", "operation", "idempotency"])
async def test_router_rejects_corrupted_wire_receipt(
    router_grpc_addr: str,
    authenticated_registered_executor_ready: AuthenticatedExecutorReadyStream,
    token_builder: TokenBuilder,
    mutation: str,
) -> None:
    """The generated executor peer cannot authorize altered or miscorrelated results."""
    ready = authenticated_registered_executor_ready
    manager = get_stream_executor_manager()
    caller = token_builder.mint_root(
        user_ctx={},
        permissions=("stream:executor",),
        project_binding=ProjectBound(_PROJECT),
        allowed_tenants=(_TENANT,),
        ttl_s=3600.0,
    )
    ref = set_current_access_token(caller)
    outgoing: asyncio.Queue[contextunit_pb2.ContextUnit | None] = asyncio.Queue()

    async def requests() -> AsyncIterator[contextunit_pb2.ContextUnit]:
        for wire in ready.requests:
            yield wire
        while (wire := await outgoing.get()) is not None:
            yield wire

    async with RouterClient(host=router_grpc_addr, token=caller) as client:
        stream = client.tool_executor_stream(requests(), metadata=ready.metadata)
        replies = aiter(stream)
        execution: asyncio.Task[object] | None = None
        try:
            registered = parse_delivery_message(wire_payload_from_field((await anext(replies)).payload))
            assert isinstance(registered, ExecutorRegistered)
            execution = asyncio.create_task(manager.execute(_PROJECT, _TOOL, {"value": "one"}, timeout=2))
            message = parse_delivery_message(wire_payload_from_field((await anext(replies)).payload))
            assert isinstance(message, DeliveryRequest)
            result: JsonDict = {"count": 1.0} if mutation == "pre-wire-numeric-digest" else {"status": "ok"}
            hashed: JsonDict = {"count": 1} if mutation == "pre-wire-numeric-digest" else result
            digest = sha256(json_dumps(hashed, sort_keys=True).encode("utf-8")).hexdigest()
            receipt = FinalDeliveryReceipt(
                delivery_id=message.delivery_id,
                operation_id=uuid4() if mutation == "operation" else message.operation_id,
                idempotency_key=uuid4() if mutation == "idempotency" else message.idempotency_key,
                executor_instance_id=ready.executor_instance_id,
                effect_state="committed",
                replay_safe=False,
                result_digest=digest,
                outcome="result",
                result={"status": "changed"} if mutation == "changed-result" else result,
            )
            await outgoing.put(ContextUnit(payload=receipt.to_payload()).to_protobuf(contextunit_pb2))
            with pytest.raises(ValueError, match="digest mismatch|conflicting final delivery receipt"):
                await execution
            executor = manager.get_executor(_PROJECT)
            assert executor is not None
            assert not executor.pending
        finally:
            _ = stream.cancel()
            if execution is not None and not execution.done():
                _ = execution.cancel()
                with suppress(asyncio.CancelledError):
                    await execution
            await outgoing.put(None)
            await manager.drain_all()
            reset_current_access_token(ref)

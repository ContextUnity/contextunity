"""Closed federated delivery manager and stream protocol tests."""

from __future__ import annotations

import asyncio
from hashlib import sha256
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import (
    ContextUnit,
    contextunit_pb2,
    router_pb2_grpc,
)
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.streaming.delivery import (
    AcceptedAck,
    DeliveryProtocolError,
    DeliveryRequest,
    DeliveryStatusRequest,
    ExecutorHeartbeat,
    ExecutorReady,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.tokens import ContextToken, ProjectBound

from contextunity.router.core.config import RouterConfig, set_core_config
from contextunity.router.core.config.main import FederatedDeliverySettings
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.observability.tool_effects import ToolAdapterTerminalError
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.stream_executors import DeliveryUnknownError, StreamExecutorManager


@pytest.fixture
def caller_token():
    token = ContextToken(
        token_id="delivery-test",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
        permissions=("stream:executor",),
    )
    ref = set_current_access_token(token)
    yield token
    reset_current_access_token(ref)


def _receipt(
    request: DeliveryRequest, instance_id: UUID, **changes: object
) -> FinalDeliveryReceipt:
    values: dict[str, object] = {
        "delivery_id": request.delivery_id,
        "operation_id": request.operation_id,
        "idempotency_key": request.idempotency_key,
        "executor_instance_id": instance_id,
        "effect_state": "committed",
        "replay_safe": False,
        "result_digest": sha256(b'{"status": "ok"}').hexdigest(),
        "outcome": "result",
        "result": {"status": "ok"},
    }
    values.update(changes)
    return FinalDeliveryReceipt.model_validate(values)


async def _take_request(queue: asyncio.Queue[dict[str, object] | None]) -> DeliveryRequest:
    payload = await queue.get()
    assert payload is not None
    message = parse_delivery_message(payload)
    assert isinstance(message, DeliveryRequest)
    return message


def _manager(**delivery_options: int) -> StreamExecutorManager:
    """Construct the manager through its public C0 configuration boundary."""
    settings = FederatedDeliverySettings(**delivery_options)
    set_core_config(RouterConfig(federated_delivery=settings))
    return StreamExecutorManager()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_delivery_requires_ack_and_returns_adapter_receipt(
    caller_token: ContextToken,
) -> None:
    manager = StreamExecutorManager()
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["write"], queue)
    task = asyncio.create_task(manager.execute("project-1", "write", {"value": 1}))
    request = await _take_request(queue)
    manager.resolve_ack(
        "project-1",
        AcceptedAck(
            delivery_id=request.delivery_id,
            operation_id=request.operation_id,
            idempotency_key=request.idempotency_key,
            executor_instance_id=instance_id,
        ),
    )
    manager.resolve_receipt("project-1", _receipt(request, instance_id))
    outcome = await task
    assert outcome.result == {"status": "ok"}
    assert outcome.effect_state == "committed"
    assert outcome.replay_safe is False


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_delivery_rejects_result_with_mismatched_receipt_digest(
    caller_token: ContextToken,
) -> None:
    manager = StreamExecutorManager()
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["write"], queue)
    task = asyncio.create_task(manager.execute("project-1", "write", {"value": 1}))
    request = await _take_request(queue)
    manager.resolve_ack(
        "project-1",
        AcceptedAck(
            delivery_id=request.delivery_id,
            operation_id=request.operation_id,
            idempotency_key=request.idempotency_key,
            executor_instance_id=instance_id,
        ),
    )
    manager.resolve_receipt(
        "project-1",
        _receipt(request, instance_id, result_digest="0" * 64),
    )

    with pytest.raises(ValueError, match="result digest mismatch"):
        await task


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_disconnect_same_executor_resumes_only_after_not_started_receipt(
    caller_token: ContextToken,
) -> None:
    manager = StreamExecutorManager()
    first: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["read"], first)
    task = asyncio.create_task(manager.execute("project-1", "read", {}))
    request = await _take_request(first)
    assert manager.unregister("project-1", send_queue=first)

    replacement: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    manager.register("project-1", instance_id, ["read"], replacement)
    status_payload = await replacement.get()
    assert status_payload is not None
    status = parse_delivery_message(status_payload)
    assert isinstance(status, DeliveryStatusRequest)
    manager.resolve_receipt(
        "project-1",
        _receipt(
            request,
            instance_id,
            effect_state="not_started",
            replay_safe=True,
            outcome="status",
            result=None,
        ),
    )
    resent = await _take_request(replacement)
    assert resent.delivery_id == request.delivery_id
    manager.resolve_ack(
        "project-1",
        AcceptedAck(
            delivery_id=request.delivery_id,
            operation_id=request.operation_id,
            idempotency_key=request.idempotency_key,
            executor_instance_id=instance_id,
        ),
    )
    manager.resolve_receipt("project-1", _receipt(request, instance_id))
    assert (await task).result == {"status": "ok"}


@pytest.mark.ordinary
def test_executor_advertisement_cannot_widen_c0_resume_window_via_config() -> None:
    manager = _manager(resume_window_seconds=7)
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    executor = manager.register(
        "project-1",
        uuid4(),
        ["write"],
        queue,
        resume_window_seconds=300,
    )
    assert executor.resume_window_seconds == 7


@pytest.mark.asyncio
@pytest.mark.slow
async def test_resume_registration_expires_without_status_or_resend_via_config(
    caller_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _manager(resume_window_seconds=1)
    first: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register(
        "project-1",
        instance_id,
        ["write"],
        first,
        resume_window_seconds=1,
    )
    task = asyncio.create_task(manager.execute("project-1", "write", {}))
    _ = await _take_request(first)
    manager.unregister("project-1", send_queue=first)

    # Advance the manager's monotonic resume clock without creating a sleeping task.
    from contextunity.router.service import stream_executors

    monotonic = stream_executors.time.monotonic
    monkeypatch.setattr(stream_executors.time, "monotonic", lambda: monotonic() + 2.0)

    replacement: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    manager.register("project-1", instance_id, ["write"], replacement)
    with pytest.raises(DeliveryUnknownError, match="window expired"):
        await task
    assert replacement.empty()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_replacement_without_original_tool_cannot_resume(
    caller_token: ContextToken,
) -> None:
    manager = StreamExecutorManager()
    first: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["write"], first)
    task = asyncio.create_task(manager.execute("project-1", "write", {}))
    request = await _take_request(first)
    manager.unregister("project-1", send_queue=first)

    replacement: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    manager.register("project-1", instance_id, ["read"], replacement)
    _ = await replacement.get()  # status request is legal; replay is not
    manager.resolve_receipt(
        "project-1",
        _receipt(
            request,
            instance_id,
            effect_state="not_started",
            replay_safe=True,
            outcome="status",
            result=None,
        ),
    )
    with pytest.raises(DeliveryUnknownError, match="resume unavailable"):
        await task
    assert replacement.empty()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_restart_unknown_never_replays(caller_token: ContextToken) -> None:
    manager = StreamExecutorManager()
    first: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    manager.register("project-1", uuid4(), ["write"], first)
    task = asyncio.create_task(manager.execute("project-1", "write", {}))
    request = await _take_request(first)
    manager.unregister("project-1", send_queue=first)
    replacement: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    new_instance = uuid4()
    manager.register("project-1", new_instance, ["write"], replacement)
    _ = await replacement.get()  # status request
    manager.resolve_receipt(
        "project-1",
        _receipt(
            request,
            new_instance,
            effect_state="unknown",
            outcome="status",
            result=None,
        ),
    )
    with pytest.raises(ToolAdapterTerminalError) as raised:
        await task
    assert raised.value.evidence.effect_state == "unknown"
    assert raised.value.evidence.receipt_id == request.delivery_id
    assert replacement.empty()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_conflicting_receipt_rejects(caller_token: ContextToken) -> None:
    manager = StreamExecutorManager()
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["write"], queue)
    task = asyncio.create_task(manager.execute("project-1", "write", {}))
    request = await _take_request(queue)
    manager.resolve_receipt(
        "project-1",
        _receipt(request, instance_id, idempotency_key=uuid4()),
    )
    with pytest.raises(ValueError, match="conflicting"):
        await task


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_observer_cancellation_removes_delivery_without_resume_or_resend(
    caller_token: ContextToken,
) -> None:
    manager = StreamExecutorManager()
    first: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["write"], first)
    task = asyncio.create_task(manager.execute("project-1", "write", {}))
    _ = await _take_request(first)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert manager.unregister("project-1", send_queue=first)
    replacement: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    manager.register("project-1", instance_id, ["write"], replacement)
    assert replacement.empty()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_ack_from_foreign_executor_instance_rejects(
    caller_token: ContextToken,
) -> None:
    manager = StreamExecutorManager()
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    instance_id = uuid4()
    manager.register("project-1", instance_id, ["write"], queue)
    task = asyncio.create_task(manager.execute("project-1", "write", {}))
    request = await _take_request(queue)
    manager.resolve_ack(
        "project-1",
        AcceptedAck(
            delivery_id=request.delivery_id,
            operation_id=request.operation_id,
            idempotency_key=request.idempotency_key,
            executor_instance_id=uuid4(),
        ),
    )
    with pytest.raises(ValueError, match="conflicting"):
        await task


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_cross_project_target_rejects_before_queueing() -> None:
    token = ContextToken(
        token_id="cross-project",
        project_binding=ProjectBound("project-a"),
        allowed_tenants=("tenant-1",),
    )
    ref = set_current_access_token(token)
    try:
        manager = StreamExecutorManager()
        queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
        manager.register("project-b", uuid4(), ["write"], queue)
        with pytest.raises(SecurityError, match="project binding"):
            await manager.execute("project-b", "write", {})
        assert queue.empty()
    finally:
        reset_current_access_token(ref)


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_pending_budget_fails_closed_via_config(caller_token: ContextToken) -> None:
    manager = _manager(max_pending_per_project=1)
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    manager.register("project-1", uuid4(), ["write"], queue)
    first = asyncio.create_task(manager.execute("project-1", "write", {}))
    _ = await _take_request(queue)
    with pytest.raises(ConnectionError, match="budget"):
        await manager.execute("project-1", "write", {})
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first


class _AsyncIterator:
    def __init__(self, messages: list[contextunit_pb2.ContextUnit]) -> None:
        self._messages = messages

    def __aiter__(self) -> _AsyncIterator:
        return self

    async def __anext__(self) -> contextunit_pb2.ContextUnit:
        if not self._messages:
            raise StopAsyncIteration
        return self._messages.pop(0)


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_tool_executor_stream_aborts_unauthenticated_over_generated_grpc_service() -> None:
    server = grpc.aio.server()
    router_pb2_grpc.add_RouterServiceServicer_to_server(DispatcherService(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    assert port != 0
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    try:
        stream = router_pb2_grpc.RouterServiceStub(channel).ToolExecutorStream(_AsyncIterator([]))
        with pytest.raises(grpc.aio.AioRpcError) as raised:
            async for _response in stream:
                raise AssertionError("unauthenticated stream yielded a response")
        assert raised.value.code() is grpc.StatusCode.UNAUTHENTICATED
    finally:
        await channel.close()
        await server.stop(0)


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_stream_reader_closes_unregistered_ready_via_dispatcher_service() -> None:
    service = DispatcherService()
    instance_id = uuid4()
    ready = ExecutorReady(
        project_id="project-1",
        executor_instance_id=instance_id,
        tools=("tool-a",),
        resume_window_seconds=300,
    )
    iterator = _AsyncIterator(
        [ContextUnit(payload=ready.to_payload()).to_protobuf(contextunit_pb2)]
    )
    token = ContextToken(
        token_id="stream",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-a", "tenant-b"),
        permissions=("stream:executor",),
    )
    auth = VerifiedAuthContext.from_token(token, "token", project_binding=ProjectBound("project-1"))
    ctx = MagicMock()

    async def abort(_code: object, details: str) -> None:
        raise RuntimeError(details)

    ctx.abort.side_effect = abort
    manager = StreamExecutorManager()
    queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
    await service.stream_reader(iterator, manager, queue, ctx, auth)
    rejected_payload = await queue.get()
    assert rejected_payload is not None
    rejected = parse_delivery_message(rejected_payload)
    assert isinstance(rejected, DeliveryProtocolError)
    assert rejected.error_code == "unregistered_tool"
    assert manager.get_executor("project-1") is None


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_stream_reader_rejects_oversized_receipt_via_configured_manager() -> None:
    service = DispatcherService()
    instance_id = uuid4()
    oversized = FinalDeliveryReceipt(
        delivery_id=uuid4(),
        operation_id=uuid4(),
        idempotency_key=uuid4(),
        executor_instance_id=instance_id,
        effect_state="committed",
        replay_safe=False,
        result_digest="d" * 64,
        outcome="result",
        result={"data": "secret" * 500},
    )
    iterator = _AsyncIterator(
        [
            ContextUnit(payload=oversized.to_payload()).to_protobuf(contextunit_pb2),
        ]
    )
    token = ContextToken(
        token_id="stream",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("project-1",),
        permissions=("stream:executor",),
    )
    auth = VerifiedAuthContext.from_token(token, "token", project_binding=ProjectBound("project-1"))
    ctx = MagicMock()

    async def abort(_code: object, details: str) -> None:
        raise RuntimeError(details)

    ctx.abort.side_effect = abort
    manager = _manager(max_message_bytes=1024)
    with pytest.raises(RuntimeError, match="malformed"):
        await service.stream_reader(iterator, manager, asyncio.Queue(), ctx, auth)


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_stream_reader_rejects_heartbeat_before_ready_via_dispatcher_service() -> None:
    service = DispatcherService()
    iterator = _AsyncIterator(
        [
            ContextUnit(
                payload=ExecutorHeartbeat(executor_instance_id=uuid4()).to_payload()
            ).to_protobuf(contextunit_pb2),
        ]
    )
    token = ContextToken(
        token_id="stream",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("project-1",),
        permissions=("stream:executor",),
    )
    auth = VerifiedAuthContext.from_token(token, "token", project_binding=ProjectBound("project-1"))
    ctx = MagicMock()

    async def abort(_code: object, details: str) -> None:
        raise RuntimeError(details)

    ctx.abort.side_effect = abort
    with pytest.raises(RuntimeError, match="executor_ready required"):
        await service.stream_reader(
            iterator,
            StreamExecutorManager(),
            asyncio.Queue(),
            ctx,
            auth,
        )


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_stream_reader_rejects_legacy_action_map_via_dispatcher_service() -> None:
    service = DispatcherService()
    legacy = ContextUnit(payload={"action": "ready", "project_id": "project-1"}).to_protobuf(
        contextunit_pb2
    )
    token = ContextToken(token_id="stream", allowed_tenants=("project-1",))
    auth = VerifiedAuthContext.from_token(token, "token")
    ctx = MagicMock()

    async def abort(_code: object, details: str) -> None:
        raise RuntimeError(details)

    ctx.abort.side_effect = abort
    with pytest.raises(RuntimeError, match="malformed"):
        await service.stream_reader(
            _AsyncIterator([legacy]),
            StreamExecutorManager(),
            asyncio.Queue(),
            ctx,
            auth,
        )

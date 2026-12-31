"""ToolExecutorStream admission and cleanup over the generated gRPC service."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from unittest.mock import MagicMock
from uuid import uuid4

import grpc
import pytest
from contextunity.core import (
    ContextUnit,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.sdk.streaming.delivery import AcceptedAck, ExecutorHeartbeat, ExecutorReady
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.stream_executors import StreamExecutorManager, get_stream_executor_manager

from services.router.tests.unit.stream_iterator_test_support import _AsyncIterator
from tests.integration_inproc.loopback import open_channel, serve_loopback
from tests.integration_inproc.router import harness as rh

pytestmark = [pytest.mark.integration, pytest.mark.inproc, pytest.mark.asyncio]

_TOOL = "search"
_DEADLINE_S = 5.0
_BUNDLE = rh.ManifestBundleBuilder().with_federated_tools(
    rh.DEFAULT_GRAPH_KEY, [{"name": _TOOL, "type": "bidi", "description": "Search project records"}]
)


class _StreamObserver:
    """Watch the process-wide manager's stream and executor lifecycle."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.manager: StreamExecutorManager = get_stream_executor_manager()
        self.tracked = 0
        self.open: set[int] = set()
        self.untracked = asyncio.Event()
        self.released = asyncio.Event()
        track = self.manager.track_stream
        untrack = self.manager.untrack_stream
        unregister = self.manager.unregister

        def _track(queue: asyncio.Queue[ContextUnitPayload | None]) -> asyncio.Event:
            self.tracked += 1
            self.open.add(id(queue))
            return track(queue)

        def _untrack(queue: asyncio.Queue[ContextUnitPayload | None], done: asyncio.Event) -> None:
            untrack(queue, done)
            self.open.discard(id(queue))
            self.untracked.set()

        def _unregister(project_id: str, send_queue: asyncio.Queue[ContextUnitPayload | None] | None = None) -> bool:
            removed = unregister(project_id, send_queue=send_queue)
            if removed:
                self.released.set()
            return removed

        monkeypatch.setattr(self.manager, "track_stream", _track)
        monkeypatch.setattr(self.manager, "untrack_stream", _untrack)
        monkeypatch.setattr(self.manager, "unregister", _unregister)


def _wire(payload: ContextUnitPayload) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _ready(*, project_id: str = rh.DEFAULT_PROJECT_ID, tool: str = _TOOL) -> ExecutorReady:
    return ExecutorReady(project_id=project_id, executor_instance_id=uuid4(), tools=(tool,), resume_window_seconds=60)


async def test_tool_executor_stream_aborts_unauthenticated_over_generated_grpc_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observer = _StreamObserver(monkeypatch)
    async with serve_loopback(
        lambda server: router_pb2_grpc.add_RouterServiceServicer_to_server(DispatcherService(), server)
    ) as address:
        assert not address.endswith(":0")
        async with open_channel(address) as channel:
            stream = router_pb2_grpc.RouterServiceStub(channel).ToolExecutorStream(_AsyncIterator([]))
            with pytest.raises(grpc.aio.AioRpcError) as raised:
                async for _response in stream:
                    raise AssertionError("unauthenticated stream yielded a response")
            assert raised.value.code() is grpc.StatusCode.UNAUTHENTICATED

    assert observer.tracked == 0
    assert observer.open == set()


@pytest.mark.parametrize(
    ("ending", "expected_code"),
    [
        ("duplicate_ready", grpc.StatusCode.FAILED_PRECONDITION),
        ("malformed", grpc.StatusCode.INVALID_ARGUMENT),
        ("instance_mismatch", grpc.StatusCode.PERMISSION_DENIED),
        ("reader_fault", grpc.StatusCode.UNKNOWN),
        ("client_cancel", grpc.StatusCode.CANCELLED),
    ],
)
async def test_registered_executor_is_released_however_its_stream_ends(
    monkeypatch: pytest.MonkeyPatch, ending: str, expected_code: grpc.StatusCode
) -> None:
    observer = _StreamObserver(monkeypatch)
    ready = _ready()

    def _fail_ack(project_id: str, ack: AcceptedAck) -> None:
        raise RuntimeError(f"ack store unavailable for {project_id}:{ack.delivery_id}")

    monkeypatch.setattr(observer.manager, "resolve_ack", _fail_ack)
    follow_ups: dict[str, ContextUnitPayload] = {
        "duplicate_ready": ready.to_payload(),
        "malformed": {"message_type": "unknown"},
        "instance_mismatch": ExecutorHeartbeat(executor_instance_id=uuid4()).to_payload(),
        "reader_fault": AcceptedAck(
            delivery_id=uuid4(),
            operation_id=uuid4(),
            idempotency_key=uuid4(),
            executor_instance_id=ready.executor_instance_id,
        ).to_payload(),
    }

    async with rh.RouterHarness() as harness:
        assert (await harness.register_manifest(_BUNDLE)).get("status") == "ok"
        token = harness.token(extra_permissions=("stream:executor",))
        metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend())
        async with harness.stub() as stub:
            call = stub.ToolExecutorStream(metadata=metadata)
            await call.write(_wire(ready.to_payload()))
            registered = await call.read()
            assert isinstance(registered, contextunit_pb2.ContextUnit)
            assert ContextUnit.from_protobuf(registered).payload["message_type"] == "executor_registered"
            assert observer.manager.is_available(rh.DEFAULT_PROJECT_ID, _TOOL)

            if ending == "client_cancel":
                _ = call.cancel()
            else:
                await call.write(_wire(follow_ups[ending]))
                with pytest.raises(grpc.aio.AioRpcError):
                    _ = await call.read()
            assert await call.code() is expected_code
            _ = await asyncio.wait_for(observer.untracked.wait(), _DEADLINE_S)
            _ = await asyncio.wait_for(observer.released.wait(), _DEADLINE_S)

    assert not observer.manager.is_available(rh.DEFAULT_PROJECT_ID, _TOOL)
    assert observer.open == set()


@pytest.mark.parametrize(
    ("project_id", "tool", "permissions"),
    [
        (rh.DEFAULT_PROJECT_ID, "not_registered", ("stream:executor",)),
        (rh.DEFAULT_PROJECT_ID, _TOOL, ()),
        ("other-project", _TOOL, ("stream:executor",)),
    ],
)
async def test_rejected_executor_never_releases_the_live_one(
    monkeypatch: pytest.MonkeyPatch, project_id: str, tool: str, permissions: tuple[str, ...]
) -> None:
    observer = _StreamObserver(monkeypatch)
    live_queue: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()

    async with rh.RouterHarness() as harness:
        assert (await harness.register_manifest(_BUNDLE)).get("status") == "ok"
        _ = observer.manager.register(rh.DEFAULT_PROJECT_ID, uuid4(), (_TOOL,), live_queue)
        try:
            token = harness.token(extra_permissions=permissions)
            metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend())
            async with harness.stub() as stub:
                call = stub.ToolExecutorStream(
                    _AsyncIterator([_wire(_ready(project_id=project_id, tool=tool).to_payload())]), metadata=metadata
                )
                try:
                    responses = [ContextUnit.from_protobuf(item).payload async for item in call]
                    assert [item.get("error_code") for item in responses] == ["unregistered_tool"]
                except grpc.aio.AioRpcError as error:
                    assert error.code() is grpc.StatusCode.PERMISSION_DENIED
                _ = await asyncio.wait_for(observer.untracked.wait(), _DEADLINE_S)
            assert observer.manager.is_available(rh.DEFAULT_PROJECT_ID, _TOOL)
        finally:
            _ = observer.manager.unregister(rh.DEFAULT_PROJECT_ID, send_queue=live_queue)


@pytest.mark.parametrize("cancel_during", ["before_ack", "send_wait", "reader_teardown"])
async def test_handler_cancellation_propagates_after_cleanup(
    monkeypatch: pytest.MonkeyPatch, cancel_during: str
) -> None:
    observer = _StreamObserver(monkeypatch)
    reader_cancelling = asyncio.Event()
    finish_reader = asyncio.Event()
    if cancel_during != "reader_teardown":
        finish_reader.set()

    async def _requests() -> AsyncGenerator[contextunit_pb2.ContextUnit]:
        yield _wire(_ready().to_payload())
        if cancel_during == "before_ack":
            # Resumed after register and ack enqueue, before the handler dequeues.
            _ = consumer.cancel()
        try:
            _ = await asyncio.Event().wait()
        except asyncio.CancelledError:
            reader_cancelling.set()
            _ = await finish_reader.wait()
            raise

    token = rh.RouterHarness.mint_token(extra_permissions=("stream:executor",))
    set_auth_context(
        VerifiedAuthContext.from_token(token, "token", project_binding=ProjectBound(rh.DEFAULT_PROJECT_ID))
    )
    service = DispatcherService()
    monkeypatch.setattr(service, "_project_tools", {rh.DEFAULT_PROJECT_ID: [_TOOL]})
    try:
        stream = service.ToolExecutorStream(_requests(), MagicMock(cancelled=MagicMock(return_value=False)))
        consumer = asyncio.ensure_future(anext(stream))
        drain: asyncio.Task[None] | None = None
        if cancel_during != "before_ack":
            _ = await consumer
            consumer = asyncio.ensure_future(anext(stream))
            if cancel_during == "reader_teardown":
                drain = asyncio.create_task(observer.manager.drain_all())
                _ = await asyncio.wait_for(reader_cancelling.wait(), _DEADLINE_S)
            else:
                await asyncio.sleep(0)
            _ = consumer.cancel()

        with pytest.raises(asyncio.CancelledError):
            _ = await consumer
        if drain is not None:
            await drain
        # Both teardown signals are published while the reader may still be closing.
        assert observer.released.is_set()
        assert not observer.manager.is_available(rh.DEFAULT_PROJECT_ID, _TOOL)
        assert observer.open == set()
    finally:
        finish_reader.set()
        reset_auth_context()

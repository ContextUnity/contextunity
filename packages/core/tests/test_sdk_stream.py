"""Project-side closed delivery protocol and idempotency tests."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Generator, Iterator
from contextlib import contextmanager
from hashlib import sha256
from threading import Event, Thread
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextUnit, contextunit_pb2, grpc_utils
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.payload import wire_payload_from_field
from contextunity.core.sdk.streaming import FederatedToolCallContext, StreamLoopControl, run_stream_loop
from contextunity.core.sdk.streaming.bidi import run_async_stream_loop
from contextunity.core.sdk.streaming.delivery import (
    AcceptedAck,
    DeliveryRequest,
    DeliveryStatusRequest,
    ExecutorReady,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.sdk.types import ToolHandler
from contextunity.core.signing import HmacBackend
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

pytestmark = pytest.mark.unit

StreamIncoming = DeliveryRequest | DeliveryStatusRequest
StreamMessageFactory = Callable[[ExecutorReady], StreamIncoming]


def _as_payload(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise TypeError("expected JSON object payload")
    return value


def _request(instance_project: str = "project-1", *, expired: bool = False) -> DeliveryRequest:
    args = _wire_args({"value": 1})
    deadline_offset = -1 if expired else 30
    return DeliveryRequest(
        delivery_id=uuid4(),
        operation_id=uuid4(),
        idempotency_key=uuid4(),
        attempt_id=uuid4(),
        project_id=instance_project,
        caller_tenant="tenant-1",
        user_id="user-1",
        tool="write",
        deadline_unix_ms=int((time.time() + deadline_offset) * 1000),
        input_digest=sha256(json_dumps(args, sort_keys=True).encode("utf-8")).hexdigest(),
        args=args,
    )


def _wire_args(args: JsonDict) -> JsonDict:
    wire = ContextUnit(payload={"args": args}).to_protobuf(contextunit_pb2)
    payload = wire_payload_from_field(wire.payload)
    wire_args = payload.get("args")
    if not is_json_dict(wire_args):
        raise TypeError("expected JSON object tool arguments")
    return wire_args


def _wire(message: StreamIncoming) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=message.to_payload()).to_protobuf(contextunit_pb2)


def _parse_wire(wire: contextunit_pb2.ContextUnit) -> object:
    return parse_delivery_message(_as_payload(wire_payload_from_field(wire.payload)))


def _messages(wires: list[contextunit_pb2.ContextUnit]) -> list[AcceptedAck | FinalDeliveryReceipt]:
    messages: list[AcceptedAck | FinalDeliveryReceipt] = []
    for wire in wires:
        parsed = _parse_wire(wire)
        assert isinstance(parsed, (AcceptedAck, FinalDeliveryReceipt))
        messages.append(parsed)
    return messages


def _unavailable_rpc(*args: object, **kwargs: object) -> object:
    _ = (args, kwargs)
    raise AssertionError("unexpected Router RPC")


def _unavailable_stream(*args: object, **kwargs: object) -> Iterator[contextunit_pb2.ContextUnit]:
    _ = (args, kwargs)
    raise AssertionError("unexpected Router streaming RPC")
    yield contextunit_pb2.ContextUnit()


class _StreamChannel:
    def __init__(self, stream: _RecordingRouterStream) -> None:
        self._stream = stream
        self.close_calls = 0

    def unary_unary(self, *args: object, **kwargs: object) -> Callable[..., object]:
        _ = (args, kwargs)
        return _unavailable_rpc

    def unary_stream(self, *args: object, **kwargs: object) -> Callable[..., Iterator[contextunit_pb2.ContextUnit]]:
        _ = (args, kwargs)
        return _unavailable_stream

    def stream_stream(self, *args: object, **kwargs: object) -> Callable[..., _RecordingStreamCall]:
        _ = (args, kwargs)
        return self._stream.ToolExecutorStream

    def close(self) -> None:
        self.close_calls += 1


class _RecordingStreamCall:
    def __init__(
        self,
        stream: _RecordingRouterStream,
        requests: Iterator[contextunit_pb2.ContextUnit],
    ) -> None:
        self._stream = stream
        self._requests = requests
        self._cancelled = Event()
        self.cancel_calls = 0

    def cancel(self) -> bool:
        self.cancel_calls += 1
        self._cancelled.set()
        return True

    def __iter__(self) -> Iterator[contextunit_pb2.ContextUnit]:
        expected_outgoing = sum(self._stream.outgoing_counts)
        ready_message: list[ExecutorReady] = []
        receiver_failures: list[BaseException] = []

        def receive_requests() -> None:
            try:
                ready = _parse_wire(next(self._requests))
                if not isinstance(ready, ExecutorReady):
                    raise RuntimeError("executor did not send ready")
                ready_message.append(ready)
                self._stream.executor_instance_id = ready.executor_instance_id
                self._stream.ready.set()
                for _ in range(expected_outgoing):
                    self._stream.outgoing.append(next(self._requests))
            except BaseException as exc:
                receiver_failures.append(exc)
            finally:
                self._stream.ready.set()
                self._stream.received.set()

        receiver = Thread(target=receive_requests, daemon=True)
        receiver.start()
        try:
            if not self._stream.ready.wait(1):
                raise RuntimeError("executor did not send ready")
            if receiver_failures:
                raise RuntimeError("executor request stream failed") from receiver_failures[0]
            ready = ready_message[0]
            for incoming in self._stream.incoming:
                yield _wire(self._stream.resolve_message(incoming, ready))
            if not self._stream.received.wait(1):
                raise RuntimeError("executor did not send expected responses")
            if receiver_failures:
                raise RuntimeError("executor request stream failed") from receiver_failures[0]
            if self._stream.fail_after_messages:
                raise RuntimeError("recording Router stream disconnected")
            if self._stream.block_until_cancelled:
                self._stream.opened.set()
                self._cancelled.wait()
        finally:
            receiver.join(timeout=1)


class _RecordingRouterStream:
    def __init__(
        self,
        incoming: list[StreamIncoming | StreamMessageFactory],
        outgoing_counts: list[int],
        *,
        fail_after_messages: bool = False,
        block_until_cancelled: bool = False,
    ) -> None:
        self.incoming = incoming
        self.outgoing_counts = outgoing_counts
        self.outgoing: list[contextunit_pb2.ContextUnit] = []
        self.executor_instance_id: UUID | None = None
        self.fail_after_messages = fail_after_messages
        self.block_until_cancelled = block_until_cancelled
        self.ready = Event()
        self.received = Event()
        self.opened = Event()
        self.call: _RecordingStreamCall | None = None

    @staticmethod
    def resolve_message(incoming: StreamIncoming | StreamMessageFactory, ready: ExecutorReady) -> StreamIncoming:
        if callable(incoming):
            return incoming(ready)
        return incoming

    def ToolExecutorStream(
        self,
        requests: Iterator[contextunit_pb2.ContextUnit],
        *,
        metadata: object,
        wait_for_ready: bool,
    ) -> _RecordingStreamCall:
        _ = (metadata, wait_for_ready)
        self.call = _RecordingStreamCall(self, requests)
        return self.call


class _ControlState:
    def __init__(self, cancel_on_admission: int | None) -> None:
        self.waits: list[float] = []
        self.activity: list[str] = []
        self.wait_started = Event()
        self.advance = Event()
        self.admission_count = 0
        self.cancel_on_admission = cancel_on_admission


class _ControlledStreamLoopControl(StreamLoopControl):
    def __init__(self, *, cancel_on_admission: int | None = None) -> None:
        super().__init__()
        self.state = _ControlState(cancel_on_admission)

    @property
    def waits(self) -> list[float]:
        return self.state.waits

    @property
    def activity(self) -> list[str]:
        return self.state.activity

    @property
    def wait_started(self) -> Event:
        return self.state.wait_started

    @contextmanager
    def admission(self) -> Generator[bool, None, None]:
        self.state.admission_count += 1
        if self.state.admission_count == self.state.cancel_on_admission:
            self.cancel()
        with super().admission() as admitted:
            yield admitted

    def wait(self, timeout: float) -> bool:
        with self.admission() as admitted:
            if not admitted:
                return True
            self.state.waits.append(timeout)
            self.state.activity.append(f"wait:{len(self.state.waits)}")
            self.state.wait_started.set()
        while not self.is_cancelled:
            if self.state.advance.wait(0.01):
                self.state.advance.clear()
                return False
        return True

    def advance_wait(self) -> None:
        self.state.wait_started.clear()
        self.state.advance.set()


class _StartupRaceControl(StreamLoopControl):
    def __init__(self) -> None:
        super().__init__()
        self.cancel_entered = Event()

    def cancel(self) -> None:
        self.cancel_entered.set()
        super().cancel()


def _run_public_stream(
    monkeypatch: pytest.MonkeyPatch,
    stream: _RecordingRouterStream,
    handler: ToolHandler,
    *,
    allowed_tenants: tuple[str, ...] = ("tenant-1",),
    max_cache_entries: int = 10,
    max_message_bytes: int = 256 * 1024,
    reconnect_stream: _RecordingRouterStream | None = None,
    final_stream: _RecordingRouterStream | None = None,
) -> tuple[
    _RecordingRouterStream,
    list[int],
    _ControlledStreamLoopControl,
    list[_StreamChannel],
    list[str],
]:
    live_stream = final_stream or _RecordingRouterStream([], [], block_until_cancelled=True)
    stream_plan = [stream]
    if reconnect_stream is not None:
        stream_plan.append(reconnect_stream)
    stream_plan.append(live_stream)
    streams = iter(stream_plan)
    unexpected_admission = Event()
    attempted_admissions = 0
    control = _ControlledStreamLoopControl()
    channels: list[_StreamChannel] = []
    registrations: list[int] = []

    def create_channel(_router_url: str) -> _StreamChannel:
        nonlocal attempted_admissions
        attempted_admissions += 1
        next_stream = next(streams, None)
        if next_stream is None:
            unexpected_admission.set()
            next_stream = _RecordingRouterStream([], [])
        channel = _StreamChannel(next_stream)
        channels.append(channel)
        control.activity.append(f"channel:{len(channels)}")
        return channel

    def register() -> str:
        registrations.append(len(channels))
        control.activity.append(f"register:{len(registrations)}")
        return "registered"

    def on_reconnect() -> None:
        control.activity.append(f"callback:{len(registrations)}")

    def run_loop() -> None:
        run_stream_loop(
            "dns:///router",
            "project-1",
            ["write"],
            handler,
            register_fn=register,
            backend=HmacBackend("project-1", "test-stream-secret"),
            allowed_tenants=allowed_tenants,
            max_cache_entries=max_cache_entries,
            max_message_bytes=max_message_bytes,
            control=control,
            on_reconnect=on_reconnect,
        )

    monkeypatch.setattr(grpc_utils, "create_channel_sync", create_channel)
    runner = Thread(target=run_loop, daemon=True)
    runner.start()

    for index in range(len(stream_plan) - 1):
        assert control.wait_started.wait(1)
        assert len(control.waits) == index + 1
        control.advance_wait()

    if final_stream is None:
        assert live_stream.opened.wait(1)
    else:
        assert control.wait_started.wait(1)
        assert len(control.waits) == len(stream_plan)
    waits_before_cancel = len(control.waits)
    registrations_before_cancel = len(registrations)
    channels_before_cancel = len(channels)
    control.cancel()
    runner.join(timeout=1)
    assert not runner.is_alive()
    if final_stream is None:
        assert live_stream.call is not None
        assert live_stream.call.cancel_calls == 1
        assert channels[-1].close_calls >= 1
    assert len(control.waits) == waits_before_cancel
    assert len(registrations) == registrations_before_cancel
    assert len(channels) == channels_before_cancel
    assert attempted_admissions == len(stream_plan)
    assert not unexpected_admission.is_set()
    return live_stream, registrations, control, channels, control.activity


def _unexpected_handler(
    tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext
) -> ContextUnitPayload:
    _ = (tool_name, args, auth_ctx)
    raise AssertionError("rejected delivery invoked the tool")


def test_delivery_ack_precedes_final_and_forwards_verified_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    request = _request()
    stream = _RecordingRouterStream([request], [2], fail_after_messages=True)
    seen: list[FederatedToolCallContext] = []

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args)
        seen.append(auth_ctx)
        return {"status": "stored"}

    reconnect = _RecordingRouterStream([request], [1])
    final_failure = _RecordingRouterStream([], [], fail_after_messages=True)
    live_stream, registrations, control, channels, activity = _run_public_stream(
        monkeypatch,
        stream,
        handler,
        reconnect_stream=reconnect,
        final_stream=final_failure,
    )
    messages = _messages(stream.outgoing)
    assert isinstance(messages[0], AcceptedAck)
    assert isinstance(messages[1], FinalDeliveryReceipt)
    assert messages[1].effect_state == "committed"
    assert seen[0].caller_tenant == "tenant-1"
    assert seen[0].operation_id == str(request.operation_id)
    assert seen[0].idempotency_key == str(request.idempotency_key)
    assert len(seen) == 1
    assert registrations == [1, 2]
    assert reconnect.executor_instance_id == stream.executor_instance_id
    assert live_stream.executor_instance_id == stream.executor_instance_id
    assert isinstance(_messages(reconnect.outgoing)[0], FinalDeliveryReceipt)
    assert len(control.waits) == 3
    assert activity == [
        "channel:1",
        "wait:1",
        "register:1",
        "callback:1",
        "channel:2",
        "wait:2",
        "register:2",
        "callback:2",
        "channel:3",
        "wait:3",
    ]
    assert len(channels) == 3
    for cancel_on_admission, expected_activity in (
        (2, ("channel:1",)),
        (3, ("channel:1", "wait:1")),
        (4, ("channel:1", "wait:1", "register:1")),
        (5, ("channel:1", "wait:1", "register:1", "callback:1")),
    ):
        _assert_cancellation_blocks_admission_boundary(
            monkeypatch,
            cancel_on_admission,
            expected_activity,
        )
    _assert_cancellation_racing_stream_start_closes_bound_transport(monkeypatch)


def _assert_cancellation_blocks_admission_boundary(
    monkeypatch: pytest.MonkeyPatch,
    cancel_on_admission: int,
    expected_activity: tuple[str, ...],
) -> None:
    stream = _RecordingRouterStream([], [], fail_after_messages=True)
    control = _ControlledStreamLoopControl(cancel_on_admission=cancel_on_admission)
    channels: list[_StreamChannel] = []
    registrations: list[int] = []

    def create_channel(_router_url: str) -> _StreamChannel:
        channel = _StreamChannel(stream)
        channels.append(channel)
        control.activity.append(f"channel:{len(channels)}")
        return channel

    def register() -> str:
        registrations.append(len(channels))
        control.activity.append(f"register:{len(registrations)}")
        return "registered"

    def on_reconnect() -> None:
        control.activity.append(f"callback:{len(registrations)}")

    def run_loop() -> None:
        run_stream_loop(
            "dns:///router",
            "project-1",
            ["write"],
            _unexpected_handler,
            register_fn=register,
            backend=HmacBackend("project-1", "test-stream-secret"),
            allowed_tenants=("tenant-1",),
            control=control,
            on_reconnect=on_reconnect,
        )

    monkeypatch.setattr(grpc_utils, "create_channel_sync", create_channel)
    runner = Thread(target=run_loop, daemon=True)
    runner.start()
    if cancel_on_admission > 2:
        assert control.wait_started.wait(1)
        control.advance_wait()
    runner.join(timeout=1)

    assert not runner.is_alive()
    assert control.is_cancelled
    assert control.activity == list(expected_activity)
    assert len(channels) == sum(item.startswith("channel:") for item in expected_activity)
    assert len(registrations) == sum(item.startswith("register:") for item in expected_activity)
    assert len(control.waits) == sum(item.startswith("wait:") for item in expected_activity)


def _assert_cancellation_racing_stream_start_closes_bound_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = _RecordingRouterStream([], [], block_until_cancelled=True)
    control = _StartupRaceControl()
    channels: list[_StreamChannel] = []
    cancellers: list[Thread] = []

    def create_channel(_router_url: str) -> _StreamChannel:
        channel = _StreamChannel(stream)
        channels.append(channel)
        canceller = Thread(target=control.cancel, daemon=True)
        cancellers.append(canceller)
        canceller.start()
        assert control.cancel_entered.wait(1)
        return channel

    def run_loop() -> None:
        run_stream_loop(
            "dns:///router",
            "project-1",
            ["write"],
            _unexpected_handler,
            backend=HmacBackend("project-1", "test-stream-secret"),
            allowed_tenants=("tenant-1",),
            control=control,
        )

    monkeypatch.setattr(grpc_utils, "create_channel_sync", create_channel)
    runner = Thread(target=run_loop, daemon=True)
    runner.start()
    assert control.cancel_entered.wait(1)
    assert len(cancellers) == 1
    cancellers[0].join(timeout=1)
    runner.join(timeout=1)

    assert not cancellers[0].is_alive()
    assert not runner.is_alive()
    assert control.is_cancelled
    assert len(channels) == 1
    assert stream.call is not None
    assert stream.call.cancel_calls == 1
    assert channels[0].close_calls >= 1


def test_duplicate_delivery_returns_cached_receipt_without_second_effect(monkeypatch: pytest.MonkeyPatch) -> None:
    request = _request()
    stream = _RecordingRouterStream([request, request], [2, 1])
    calls = 0

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args, auth_ctx)
        nonlocal calls
        calls += 1
        return {"status": "stored"}

    _run_public_stream(monkeypatch, stream, handler)
    messages = _messages(stream.outgoing)
    assert calls == 1
    assert isinstance(messages[-1], FinalDeliveryReceipt)
    assert messages[-1].delivery_id == request.delivery_id


@pytest.mark.parametrize(
    ("delivery", "allowed_tenants", "error"),
    [
        (_request("project-2"), ("tenant-1",), "project mismatch"),
        (_request().model_copy(update={"tool": "read"}), ("tenant-1",), "tool is not registered"),
        (_request(), ("tenant-2",), "outside executor scope"),
    ],
)
def test_delivery_rejects_unregistered_tool_and_cross_tenant_scope(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    delivery: DeliveryRequest,
    allowed_tenants: tuple[str, ...],
    error: str,
) -> None:
    stream = _RecordingRouterStream([delivery], [0])
    _run_public_stream(
        monkeypatch,
        stream,
        _unexpected_handler,
        allowed_tenants=allowed_tenants,
    )
    assert stream.outgoing == []
    assert error in caplog.text


def test_idempotency_capacity_never_evicts_committed_receipt_or_starts_new_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _request()
    second = _request()
    stream = _RecordingRouterStream([first, second], [2, 1])
    calls = 0

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args, auth_ctx)
        nonlocal calls
        calls += 1
        return {"status": "stored"}

    _run_public_stream(monkeypatch, stream, handler, max_cache_entries=1)
    messages = _messages(stream.outgoing)
    capacity = messages[-1]
    assert calls == 1
    assert isinstance(capacity, FinalDeliveryReceipt)
    assert capacity.delivery_id == second.delivery_id
    assert capacity.effect_state == "unknown"
    assert capacity.error_code == "idempotency_capacity"


def test_same_idempotency_key_with_new_delivery_reuses_receipt_without_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _request()
    duplicate = first.model_copy(update={"delivery_id": uuid4(), "attempt_id": uuid4()})
    stream = _RecordingRouterStream([first, duplicate], [2, 1])
    calls = 0

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args, auth_ctx)
        nonlocal calls
        calls += 1
        return {"status": "stored"}

    _run_public_stream(monkeypatch, stream, handler)
    messages = _messages(stream.outgoing)
    duplicate_receipt = messages[-1]
    assert calls == 1
    assert isinstance(duplicate_receipt, FinalDeliveryReceipt)
    assert duplicate_receipt.delivery_id == duplicate.delivery_id


def test_conflicting_delivery_identity_rejects_before_effect(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    first = _request()
    conflicting = first.model_copy(update={"caller_tenant": "tenant-2"})
    stream = _RecordingRouterStream([first, conflicting], [2, 0])
    calls = 0

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args, auth_ctx)
        nonlocal calls
        calls += 1
        return {"status": "stored"}

    _run_public_stream(
        monkeypatch,
        stream,
        handler,
        allowed_tenants=("tenant-1", "tenant-2"),
    )
    assert calls == 1
    assert "conflicting" in caplog.text


def test_input_digest_mismatch_rejects_before_ack_or_effect(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    request = _request().model_copy(update={"input_digest": "0" * 64})
    stream = _RecordingRouterStream([request], [0])
    _run_public_stream(monkeypatch, stream, _unexpected_handler)
    assert stream.outgoing == []
    assert "digest mismatch" in caplog.text


@pytest.mark.parametrize(
    ("same_instance", "effect_state", "replay_safe"),
    ((True, "not_started", True), (False, "unknown", False)),
    ids=("same_process", "after_restart"),
)
def test_status_missing_is_replay_safe_only_in_same_process(
    monkeypatch: pytest.MonkeyPatch,
    same_instance: bool,
    effect_state: str,
    replay_safe: bool,
) -> None:
    request = _request()

    def status_for(ready: ExecutorReady) -> DeliveryStatusRequest:
        return DeliveryStatusRequest(
            delivery_id=request.delivery_id,
            operation_id=request.operation_id,
            idempotency_key=request.idempotency_key,
            previous_executor_instance_id=ready.executor_instance_id if same_instance else uuid4(),
        )

    stream = _RecordingRouterStream([status_for], [1])
    _run_public_stream(monkeypatch, stream, _unexpected_handler)
    receipt = _messages(stream.outgoing)[0]
    assert isinstance(receipt, FinalDeliveryReceipt)
    assert receipt.effect_state == effect_state
    assert receipt.replay_safe is replay_safe


def test_receipt_rejects_result_without_committed_effect_state() -> None:
    request = _request()
    with pytest.raises(ValueError, match="committed"):
        FinalDeliveryReceipt(
            delivery_id=request.delivery_id,
            operation_id=request.operation_id,
            idempotency_key=request.idempotency_key,
            executor_instance_id=uuid4(),
            effect_state="unknown",
            replay_safe=False,
            result_digest="b" * 64,
            outcome="result",
            result={"status": "ambiguous"},
        )


def test_unknown_version_and_legacy_action_map_reject() -> None:
    with pytest.raises(ValueError):
        parse_delivery_message({"action": "execute"})
    payload = _request().to_payload()
    payload["schema_version"] = "contextunity.tool-delivery/v2"
    with pytest.raises(ValueError):
        parse_delivery_message(payload)


def test_expired_delivery_returns_unknown_receipt_without_effect(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = _RecordingRouterStream([_request(expired=True)], [1])
    _run_public_stream(monkeypatch, stream, _unexpected_handler)
    receipt = _messages(stream.outgoing)[0]
    assert isinstance(receipt, FinalDeliveryReceipt)
    assert receipt.effect_state == "unknown"
    assert receipt.error_code == "deadline_expired"


def test_oversized_result_becomes_bounded_committed_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    request = _request()
    stream = _RecordingRouterStream([request], [2])

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args, auth_ctx)
        return {"secret": "x" * 10_000}

    _run_public_stream(monkeypatch, stream, handler, max_message_bytes=1024)
    receipt = _messages(stream.outgoing)[-1]
    assert isinstance(receipt, FinalDeliveryReceipt)
    assert receipt.effect_state == "committed"
    assert receipt.outcome == "error"
    assert receipt.error_code == "result_too_large"
    assert "secret" not in repr(receipt)


def test_handler_failure_is_unknown_and_redacts_exception_text(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = _RecordingRouterStream([_request()], [2])

    def handler(tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ContextUnitPayload:
        _ = (tool_name, args, auth_ctx)
        raise RuntimeError("secret database text")

    _run_public_stream(monkeypatch, stream, handler)
    serialized = [_as_payload(wire_payload_from_field(wire.payload)) for wire in stream.outgoing]
    assert all("secret database text" not in str(item) for item in serialized)
    receipt = parse_delivery_message(serialized[-1])
    assert isinstance(receipt, FinalDeliveryReceipt)
    assert receipt.effect_state == "unknown"


def test_async_stream_loop_uses_executor_ready_and_cancels_active_call() -> None:
    class AsyncRecordingCall:
        def __init__(self, requests: AsyncIterator[contextunit_pb2.ContextUnit]) -> None:
            self._requests = requests
            self._cancelled = asyncio.Event()
            self.opened = asyncio.Event()
            self.cancel_calls = 0
            self.ready: ExecutorReady | None = None

        def __aiter__(self) -> AsyncRecordingCall:
            return self

        async def __anext__(self) -> contextunit_pb2.ContextUnit:
            if self.ready is None:
                ready = _parse_wire(await anext(self._requests))
                assert isinstance(ready, ExecutorReady)
                self.ready = ready
                self.opened.set()
            await self._cancelled.wait()
            raise StopAsyncIteration

        def cancel(self) -> bool:
            self.cancel_calls += 1
            self._cancelled.set()
            return True

    async def scenario() -> None:
        control = StreamLoopControl()
        call: AsyncRecordingCall | None = None

        def open_stream(
            requests: AsyncIterator[contextunit_pb2.ContextUnit],
        ) -> AsyncRecordingCall:
            nonlocal call
            call = AsyncRecordingCall(requests)
            return call

        task = asyncio.create_task(
            run_async_stream_loop(
                open_stream,
                project_id="project-1",
                tool_names=["write"],
                tool_handler=_unexpected_handler,
                control=control,
            )
        )
        while call is None:
            await asyncio.sleep(0)
        await asyncio.wait_for(call.opened.wait(), timeout=1)
        control.cancel()
        await asyncio.wait_for(task, timeout=1)
        assert call.ready is not None
        assert call.cancel_calls == 1

    asyncio.run(scenario())

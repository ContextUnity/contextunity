"""In-process gRPC transport coverage for ServiceHealthReader."""
# ruff: noqa: I001

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

import grpc
import pytest
from pydantic import ValidationError

from grpc_health.v1 import health_pb2, health_pb2_grpc

from contextunity.core.config import SharedConfig
from contextunity.core.discovery import ServiceInfo
from contextunity.core.service_health import (
    ServiceDegradationCode,
    ServiceDegradationSignal,
    ServiceDegradationSnapshot,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
    reader as reader_module,
)
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.grpc import GRPC_HEALTH_SERVICE_NAMES, install_standard_health
from contextunity.core.service_health.reader import ServiceHealthReader, ServiceHealthReaderTimeouts
from contextunity.core.service_health.redis import SnapshotReadResult

_RUNTIME = UUID("00000000-0000-4000-8000-000000000455")
_RUNTIME_B = UUID("00000000-0000-4000-8000-000000000456")
_NOW = datetime(2026, 7, 20, 16, 0, tzinfo=UTC)
_READER_DEADLINE_SECONDS = 0.1
_SLOW_HTTP_READER_DEADLINE_SECONDS = 1.0
_SLOW_HTTP_COMPLETION_DEADLINE_SECONDS = 1.5
_SERVER_READINESS_TIMEOUT_SECONDS = 2
_PEER_CLEANUP_TIMEOUT_SECONDS = 10
_WORKER_TARGET = ServiceHealthTarget(transport="grpc", health_service=GRPC_HEALTH_SERVICE_NAMES["worker"])
_IDENTITY = ServiceRuntimeIdentity(
    environment="local",
    service="worker",
    instance="default",
    runtime_id=_RUNTIME,
    target=_WORKER_TARGET,
)


@runtime_checkable
class _HealthStub(Protocol):
    async def Check(
        self,
        request: health_pb2.HealthCheckRequest,
        *,
        timeout: float,
    ) -> health_pb2.HealthCheckResponse: ...


def _config(*, degradation: bool = False) -> SharedConfig:
    payload: dict[str, object] = {
        "local_mode": True,
        "redis": {"enabled": True, "url": "redis://localhost:6379"},
    }
    if degradation:
        payload["service_degradation"] = {"enabled": True, "environment": "local"}
    return SharedConfig.model_validate(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("read_seconds", 60.1),
        ("dns_seconds", 30.1),
        ("discovery_seconds", 30.1),
        ("probe_seconds", 30.1),
    ),
)
def test_reader_timeouts_reject_excessive_finite_values(field: str, value: float) -> None:
    with pytest.raises(ValidationError) as error:
        ServiceHealthReaderTimeouts(**{field: value})
    assert error.value.errors(include_url=False)[0]["loc"] == (field,)


def _row(
    *,
    endpoint: str,
    instance: str = "default",
    runtime_id: UUID = _RUNTIME,
    service: str = "worker",
    target: ServiceHealthTarget | None = None,
) -> ServiceInfo:
    return ServiceInfo(
        service=service,
        instance=instance,
        endpoint=endpoint,
        runtime_id=runtime_id,
        health_target=target or _WORKER_TARGET,
    )


def _signal() -> ServiceDegradationSignal:
    return ServiceDegradationSignal(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        first_observed_at=_NOW,
        last_observed_at=_NOW,
        count=1,
    )


def _patch_discover(monkeypatch: pytest.MonkeyPatch, rows: list[ServiceInfo]) -> None:
    def discover(**_kwargs: object) -> list[ServiceInfo]:
        return list(rows)

    monkeypatch.setattr(reader_module, "discover_services", discover)


def _patch_discover_batches(monkeypatch: pytest.MonkeyPatch, batches: list[list[ServiceInfo]]) -> None:
    def discover(**_kwargs: object) -> list[ServiceInfo]:
        return list(batches.pop(0))

    monkeypatch.setattr(reader_module, "discover_services", discover)


class _SlowHealthRequest:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.finished = asyncio.Event()
        self.release = asyncio.Event()


class _SlowHealthServicer:
    def __init__(self, slow_request: _SlowHealthRequest) -> None:
        self.slow_request = slow_request

    async def check(
        self,
        request: health_pb2.HealthCheckRequest,
        context: grpc.aio.ServicerContext[health_pb2.HealthCheckRequest, health_pb2.HealthCheckResponse],
    ) -> health_pb2.HealthCheckResponse:
        del request, context
        self.slow_request.started.set()
        try:
            await self.slow_request.release.wait()
        except asyncio.CancelledError:
            self.slow_request.cancelled.set()
            raise
        finally:
            self.slow_request.finished.set()
        return health_pb2.HealthCheckResponse(status=health_pb2.HealthCheckResponse.SERVING)


@asynccontextmanager
async def _slow_health_worker(slow_request: _SlowHealthRequest) -> AsyncGenerator[int, None]:
    server = grpc.aio.server()
    servicer = _SlowHealthServicer(slow_request)
    handler = grpc.unary_unary_rpc_method_handler(
        servicer.check,
        request_deserializer=health_pb2.HealthCheckRequest.FromString,
        response_serializer=health_pb2.HealthCheckResponse.SerializeToString,
    )
    server.add_generic_rpc_handlers(
        (grpc.method_handlers_generic_handler("grpc.health.v1.Health", {"Check": handler}),)
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield port
    finally:
        await server.stop(grace=0)


@asynccontextmanager
async def _serving_worker() -> AsyncGenerator[int, None]:
    server = grpc.aio.server()
    lifecycle = install_standard_health(server, service="worker")
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    await lifecycle.set_serving()
    try:
        yield port
    finally:
        await server.stop(grace=0)


async def _assert_worker_serving(port: int) -> None:
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    try:
        stub_candidate: object = health_pb2_grpc.HealthStub(channel)
        assert isinstance(stub_candidate, _HealthStub)
        response = await stub_candidate.Check(
            health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]),
            timeout=_SERVER_READINESS_TIMEOUT_SECONDS,
        )
    finally:
        await channel.close()
    assert response.status == health_pb2.HealthCheckResponse.SERVING


class _SlowHttpPeer:
    def __init__(self) -> None:
        self.handler_started = asyncio.Event()
        self.valid_request_received = asyncio.Event()
        self.peer_eof = asyncio.Event()
        self.release = asyncio.Event()
        self.handler_finished = asyncio.Event()


@asynccontextmanager
async def _slow_http_peer(peer: _SlowHttpPeer) -> AsyncGenerator[int, None]:
    connections: list[asyncio.StreamWriter] = []
    port = 0

    async def withhold_response(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connections.append(writer)
        peer.handler_started.set()
        try:
            try:
                request = await reader.readuntil(b"\r\n\r\n")
            except asyncio.IncompleteReadError:
                # Reader cancellation may close a just-opened test connection
                # before HTTPX has written complete request headers.
                return
            request_lines = request.decode("ascii").split("\r\n")
            if request_lines[0] == "GET /healthz HTTP/1.1" and f"Host: 127.0.0.1:{port}" in request_lines:
                peer.valid_request_received.set()
            while await reader.read(1_024):
                pass
            peer.peer_eof.set()
            await peer.release.wait()
        finally:
            writer.close()
            await asyncio.gather(writer.wait_closed(), return_exceptions=True)
            peer.handler_finished.set()

    server = await asyncio.start_server(withhold_response, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield port
    finally:
        server.close()
        await server.wait_closed()
        for writer in connections:
            writer.close()
        await asyncio.gather(*(writer.wait_closed() for writer in connections), return_exceptions=True)


class _Store:
    def __init__(self, snapshots: list[SnapshotReadResult | Exception]) -> None:
        self.snapshots = snapshots

    async def read_snapshot(self, _identity: ServiceRuntimeIdentity) -> SnapshotReadResult:
        result = self.snapshots.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def close(self) -> None:
        return None


def _patch_store(monkeypatch: pytest.MonkeyPatch, store: _Store) -> None:
    async def factory(_config: ResolvedServiceDegradationConfig) -> _Store:
        return store

    monkeypatch.setattr(reader_module, "create_redis_degradation_store", factory)


@pytest.mark.asyncio
async def test_reader_reconciles_active_then_observed_recovery_without_changing_liveness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = ServiceDegradationSnapshot(identity=_IDENTITY, revision=1, updated_at=_NOW, signals=(_signal(),))
    store = _Store(
        [
            SnapshotReadResult.valid(snapshot),
            ConnectionError("Redis unavailable"),
            SnapshotReadResult.valid(snapshot.model_copy(update={"revision": 2, "signals": ()})),
        ]
    )
    _patch_store(monkeypatch, store)
    async with _serving_worker() as port:
        _patch_discover(monkeypatch, [_row(endpoint=f"127.0.0.1:{port}")])
        reader = ServiceHealthReader(_config(degradation=True))
        active, unavailable, recovered = await reader.read(), await reader.read(), await reader.read()
    assert active[0].liveness == unavailable[0].liveness == recovered[0].liveness == "serving"
    assert (active[0].degradation, unavailable[0].degradation, recovered[0].degradation) == (
        "active",
        "unknown",
        "recovered",
    )


@pytest.mark.asyncio
async def test_reader_skips_one_malformed_registry_row_without_losing_valid_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _serving_worker() as port:
        _patch_discover(
            monkeypatch,
            [_row(endpoint=f"127.0.0.1:{port}", instance="INVALID/INSTANCE"), _row(endpoint=f"127.0.0.1:{port}")],
        )
        views = await ServiceHealthReader(_config()).read()
    assert [(view.identity.instance, view.liveness) for view in views if view.identity] == [("default", "serving")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        pytest.param(("127.0.0.1",), "serving", id="single-address"),
        pytest.param(("::1", "127.0.0.1"), "serving", id="ipv6-loopback-first-without-listener"),
    ],
)
async def test_grpc_probe_reaches_validated_address_through_real_channel(
    monkeypatch: pytest.MonkeyPatch,
    answers: tuple[str, ...],
    expected: str,
) -> None:
    """Registry rows and direct probes try every validated DNS answer in order."""
    async with _serving_worker() as port:
        calls: list[tuple[str, object]] = []

        def lookup(host: str, port_num: object, *_args: object, **_kwargs: object) -> list[object]:
            calls.append((host, port_num))
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port_num)) for address in answers]

        monkeypatch.setattr(socket, "getaddrinfo", lookup)
        _patch_discover(monkeypatch, [_row(endpoint=f"worker.internal:{port}")])
        reader = ServiceHealthReader(_config(), timeouts=ServiceHealthReaderTimeouts(probe_seconds=0.5))
        views = await reader.read()
        direct = await reader.probe_endpoint(f"worker.internal:{port}", _WORKER_TARGET)
    assert views[0].liveness == expected
    assert direct == expected
    assert calls == [("worker.internal", port), ("worker.internal", port)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "second", (SnapshotReadResult.absent(), SnapshotReadResult.invalid()), ids=("absent", "invalid")
)
async def test_invalid_snapshot_never_becomes_recovered_and_disappeared_runtime_is_pruned(
    monkeypatch: pytest.MonkeyPatch, second: SnapshotReadResult
) -> None:
    active = ServiceDegradationSnapshot(identity=_IDENTITY, revision=1, updated_at=_NOW, signals=(_signal(),))
    store = _Store(
        [
            SnapshotReadResult.valid(active),
            second,
            SnapshotReadResult.valid(active.model_copy(update={"revision": 2, "signals": ()})),
        ]
    )
    _patch_store(monkeypatch, store)
    batches: list[list[ServiceInfo]] = []
    _patch_discover_batches(monkeypatch, batches)
    async with _serving_worker() as port:
        peer = _row(endpoint=f"127.0.0.1:{port}")
        batches.extend([[peer], [peer], [], [peer]])
        reader = ServiceHealthReader(_config(degradation=True))
        assert (await reader.read())[0].degradation == "active"
        assert (await reader.read())[0].degradation == "unknown"
        assert await reader.read() == ()
        assert (await reader.read())[0].degradation == "recovered"


@pytest.mark.asyncio
async def test_reader_isolates_rejected_endpoint_and_returns_completed_peer(monkeypatch: pytest.MonkeyPatch) -> None:
    async with _serving_worker() as port:
        _patch_discover(
            monkeypatch,
            [
                _row(
                    endpoint="8.8.8.8:80",
                    instance="first",
                    service="forge",
                    target=ServiceHealthTarget(transport="http", health_path="/healthz"),
                ),
                _row(endpoint=f"127.0.0.1:{port}", instance="second", runtime_id=_RUNTIME_B),
            ],
        )
        views = await ServiceHealthReader(_config()).read()
    assert [(view.identity.instance, view.liveness) for view in views if view.identity] == [
        ("first", "unavailable"),
        ("second", "serving"),
    ]


@pytest.mark.asyncio
async def test_reader_returns_fast_peer_when_another_probe_exceeds_global_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slow_request = _SlowHealthRequest()
    async with _slow_health_worker(slow_request) as slow_port, _serving_worker() as fast_port:
        await _assert_worker_serving(fast_port)
        _patch_discover(
            monkeypatch,
            [
                _row(endpoint=f"127.0.0.1:{slow_port}", instance="slow"),
                _row(endpoint=f"127.0.0.1:{fast_port}", instance="fast"),
            ],
        )
        read_task = asyncio.create_task(
            ServiceHealthReader(
                _config(), timeouts=ServiceHealthReaderTimeouts(read_seconds=_READER_DEADLINE_SECONDS)
            ).read()
        )
        try:
            await asyncio.wait_for(slow_request.started.wait(), timeout=_SERVER_READINESS_TIMEOUT_SECONDS)
            views = await read_task
        finally:
            if not read_task.done():
                read_task.cancel()
            await asyncio.gather(read_task, return_exceptions=True)
        assert await asyncio.wait_for(slow_request.cancelled.wait(), timeout=_SERVER_READINESS_TIMEOUT_SECONDS)
        assert await asyncio.wait_for(slow_request.finished.wait(), timeout=_SERVER_READINESS_TIMEOUT_SECONDS)
    assert [(view.identity.instance, view.liveness) for view in views if view.identity] == [("fast", "serving")]


@pytest.mark.asyncio
async def test_reader_closes_slow_http_peer_after_global_read_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slow_http_peer = _SlowHttpPeer()
    async with _slow_http_peer(slow_http_peer) as slow_port, _serving_worker() as fast_port:
        await _assert_worker_serving(fast_port)
        _patch_discover(
            monkeypatch,
            [
                _row(
                    endpoint=f"127.0.0.1:{slow_port}",
                    instance="slow-http",
                    runtime_id=_RUNTIME_B,
                    service="forge",
                    target=ServiceHealthTarget(transport="http", health_path="/healthz"),
                ),
                _row(endpoint=f"127.0.0.1:{fast_port}", instance="fast-grpc"),
            ],
        )
        read_task = asyncio.create_task(
            ServiceHealthReader(
                _config(),
                timeouts=ServiceHealthReaderTimeouts(
                    read_seconds=_SLOW_HTTP_READER_DEADLINE_SECONDS,
                    probe_seconds=2,
                ),
            ).read()
        )
        try:
            async with asyncio.timeout(_SLOW_HTTP_COMPLETION_DEADLINE_SECONDS):
                await slow_http_peer.valid_request_received.wait()
                views = await read_task
            assert [(view.identity.instance, view.liveness) for view in views if view.identity] == [
                ("fast-grpc", "serving")
            ]
            await asyncio.wait_for(slow_http_peer.peer_eof.wait(), timeout=_PEER_CLEANUP_TIMEOUT_SECONDS)
        finally:
            slow_http_peer.release.set()
            if not read_task.done():
                read_task.cancel()
            await asyncio.gather(read_task, return_exceptions=True)
            if slow_http_peer.handler_started.is_set():
                await asyncio.wait_for(slow_http_peer.handler_finished.wait(), timeout=_PEER_CLEANUP_TIMEOUT_SECONDS)
        if slow_http_peer.handler_started.is_set():
            assert slow_http_peer.handler_finished.is_set()


@pytest.mark.asyncio
async def test_reader_reuses_store_reconnects_after_failure_and_closes_once(monkeypatch: pytest.MonkeyPatch) -> None:
    class ClosingStore(_Store):
        def __init__(self, snapshots: list[SnapshotReadResult | Exception]) -> None:
            super().__init__(snapshots)
            self.close_calls = 0

        async def close(self) -> None:
            self.close_calls += 1

    created: list[ClosingStore] = []
    first, second = (
        ClosingStore([ConnectionError("redis unavailable")]),
        ClosingStore([SnapshotReadResult.invalid(), SnapshotReadResult.invalid()]),
    )

    async def factory(_config: ResolvedServiceDegradationConfig) -> ClosingStore:
        store = first if not created else second
        created.append(store)
        return store

    monkeypatch.setattr(reader_module, "create_redis_degradation_store", factory)
    async with _serving_worker() as port:
        _patch_discover(monkeypatch, [_row(endpoint=f"127.0.0.1:{port}")])
        reader = ServiceHealthReader(_config(degradation=True))
        await reader.read()
        await reader.read()
        await reader.read()
        await reader.aclose()
    assert created == [first, second]
    assert (first.close_calls, second.close_calls) == (1, 1)


pytestmark = [pytest.mark.integration, pytest.mark.inproc]

"""ServiceHealthReader global read deadline cancels slow gRPC and HTTP peers and keeps the fast one."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Protocol, runtime_checkable

import grpc
import pytest
from contextunity.core.discovery import ServiceInfo
from contextunity.core.service_health import ServiceHealthTarget
from contextunity.core.service_health.grpc import GRPC_HEALTH_SERVICE_NAMES
from contextunity.core.service_health.reader import ServiceHealthReader, ServiceHealthReaderTimeouts
from grpc_health.v1 import health_pb2, health_pb2_grpc

from tests.integration_inproc.core.service_health_reader_support import (
    RUNTIME_B,
    patch_discover,
    reader_config,
    registry_row,
    serving_worker,
)
from tests.integration_inproc.loopback import open_channel, serve_loopback

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


_READER_DEADLINE_SECONDS = 0.1
_SLOW_HTTP_READER_DEADLINE_SECONDS = 1.0
_SLOW_HTTP_COMPLETION_DEADLINE_SECONDS = 1.5
_SERVER_READINESS_TIMEOUT_SECONDS = 2
_PEER_CLEANUP_TIMEOUT_SECONDS = 10


@runtime_checkable
class _HealthStub(Protocol):
    async def Check(
        self,
        request: health_pb2.HealthCheckRequest,
        *,
        timeout: float,
    ) -> health_pb2.HealthCheckResponse: ...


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
async def _slow_health_worker(slow_request: _SlowHealthRequest) -> AsyncGenerator[int]:
    servicer = _SlowHealthServicer(slow_request)
    handler = grpc.unary_unary_rpc_method_handler(
        servicer.check,
        request_deserializer=health_pb2.HealthCheckRequest.FromString,
        response_serializer=health_pb2.HealthCheckResponse.SerializeToString,
    )
    generic = grpc.method_handlers_generic_handler("grpc.health.v1.Health", {"Check": handler})
    async with serve_loopback(lambda server: server.add_generic_rpc_handlers((generic,))) as address:
        yield int(address.rsplit(":", 1)[1])


async def _assert_worker_serving(port: int) -> None:
    async with open_channel(f"127.0.0.1:{port}") as channel:
        stub_candidate: object = health_pb2_grpc.HealthStub(channel)
        assert isinstance(stub_candidate, _HealthStub)
        response = await stub_candidate.Check(
            health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]),
            timeout=_SERVER_READINESS_TIMEOUT_SECONDS,
        )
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


def _slow_http_and_fast_rows(slow_port: int, fast_port: int) -> list[ServiceInfo]:
    return [
        registry_row(
            endpoint=f"127.0.0.1:{slow_port}",
            instance="slow-http",
            runtime_id=RUNTIME_B,
            service="forge",
            target=ServiceHealthTarget(transport="http", health_path="/healthz"),
        ),
        registry_row(endpoint=f"127.0.0.1:{fast_port}", instance="fast-grpc"),
    ]


@pytest.mark.asyncio
async def test_reader_returns_fast_peer_when_another_probe_exceeds_global_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slow_request = _SlowHealthRequest()
    async with _slow_health_worker(slow_request) as slow_port, serving_worker() as fast_port:
        await _assert_worker_serving(fast_port)
        patch_discover(
            monkeypatch,
            [
                registry_row(endpoint=f"127.0.0.1:{slow_port}", instance="slow"),
                registry_row(endpoint=f"127.0.0.1:{fast_port}", instance="fast"),
            ],
        )
        read_task = asyncio.create_task(
            ServiceHealthReader(
                reader_config(), timeouts=ServiceHealthReaderTimeouts(read_seconds=_READER_DEADLINE_SECONDS)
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
    async with _slow_http_peer(slow_http_peer) as slow_port, serving_worker() as fast_port:
        await _assert_worker_serving(fast_port)
        patch_discover(monkeypatch, _slow_http_and_fast_rows(slow_port, fast_port))
        read_task = asyncio.create_task(
            ServiceHealthReader(
                reader_config(),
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

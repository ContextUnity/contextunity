"""Official gRPC health lifecycle and exact public-method boundary."""

from __future__ import annotations

import asyncio
import os
import signal
from contextlib import suppress
from typing import Protocol, runtime_checkable
from uuid import UUID

import grpc
import pytest
from contextunity.core.auth_posture import AuthRuntimePosture
from contextunity.core.grpc_utils import graceful_shutdown
from contextunity.core.security.interceptors import ServicePermissionInterceptor
from contextunity.core.service_health import ServiceHealthTarget, ServiceRuntimeIdentity
from contextunity.core.service_health.grpc import (
    GRPC_HEALTH_SERVICE_NAMES,
    StandardGrpcHealthLifecycle,
    install_standard_health,
)
from contextunity.core.service_health.runtime import ServiceRuntimeHandle
from grpc_health.v1 import health_pb2, health_pb2_grpc

_ADMITTED_REFLECTION_METHODS = (
    "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
    "/grpc.reflection.v1alpha.ServerReflection/ServerReflectionInfo",
)
_LOOKALIKE_METHODS = (
    "/grpc.health.v1.Health/CheckExtra",
    "/grpc.reflection.v1.ServerReflection/Other",
    "/evil.grpc.health.v1.Health/Check",
    "/contextunity.router.RouterService/grpc.health.v1",
)
_SHUTDOWN_DEADLINE_SECONDS = 2.0


@runtime_checkable
class _HealthCheckStub(Protocol):
    async def Check(
        self,
        request: health_pb2.HealthCheckRequest,
        *,
        timeout: float | None = None,
    ) -> health_pb2.HealthCheckResponse: ...


def _identity_bytes(value: bytes) -> bytes:
    return value


class _ExactPathUnaryHandler(grpc.GenericRpcHandler):
    def service(
        self,
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler[bytes, bytes] | None:
        method_raw: object = handler_call_details.method
        method = method_raw.decode("ascii") if isinstance(method_raw, bytes) else str(method_raw)
        if method not in _ADMITTED_REFLECTION_METHODS and method not in _LOOKALIKE_METHODS:
            return None

        async def _ok(_request: bytes, _context: grpc.aio.ServicerContext[bytes, bytes]) -> bytes:
            return b"ok"

        return grpc.unary_unary_rpc_method_handler(
            _ok,
            request_deserializer=_identity_bytes,
            response_serializer=_identity_bytes,
        )


def _health_stub(channel: grpc.aio.Channel) -> _HealthCheckStub:
    candidate: object = health_pb2_grpc.HealthStub(channel)
    if not isinstance(candidate, _HealthCheckStub):
        raise TypeError("official gRPC health stub does not satisfy Check contract")
    return candidate


async def _invoke_bytes(channel: grpc.aio.Channel, method: str, payload: bytes) -> bytes:
    rpc = channel.unary_unary(
        method,
        request_serializer=_identity_bytes,
        response_deserializer=_identity_bytes,
    )
    return await rpc(payload)


async def _close_channel_and_stop_server(channel: grpc.aio.Channel, server: grpc.aio.Server) -> None:
    try:
        await asyncio.wait_for(channel.close(), timeout=_SHUTDOWN_DEADLINE_SECONDS)
    finally:
        await asyncio.wait_for(server.stop(grace=0), timeout=_SHUTDOWN_DEADLINE_SECONDS)


async def _start_intercepted_health_server() -> tuple[grpc.aio.Server, grpc.aio.Channel, StandardGrpcHealthLifecycle]:
    interceptor = ServicePermissionInterceptor(
        {},
        service_name="worker",
        posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
    )
    server = grpc.aio.server(interceptors=[interceptor])
    lifecycle = install_standard_health(server, service="worker")
    _ = server.add_generic_rpc_handlers((_ExactPathUnaryHandler(),))
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    await lifecycle.set_serving()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    return server, channel, lifecycle


@pytest.mark.asyncio
async def test_health_and_reflection_admit_without_token_and_lookalikes_deny() -> None:
    server, channel, _lifecycle = await _start_intercepted_health_server()
    stub = _health_stub(channel)
    try:
        check = await stub.Check(health_pb2.HealthCheckRequest(service=""))
        assert check.status == health_pb2.HealthCheckResponse.SERVING

        for method in _ADMITTED_REFLECTION_METHODS:
            admitted = await _invoke_bytes(channel, method, b"")
            assert admitted == b"ok"

        for method in _LOOKALIKE_METHODS:
            with pytest.raises(grpc.aio.AioRpcError) as denied:
                _ = await _invoke_bytes(channel, method, b"")
            assert denied.value.code() in {
                grpc.StatusCode.UNAUTHENTICATED,
                grpc.StatusCode.PERMISSION_DENIED,
            }
    finally:
        await _close_channel_and_stop_server(channel, server)


@pytest.mark.asyncio
async def test_official_health_sets_aggregate_and_exact_named_service() -> None:
    server = grpc.aio.server()
    lifecycle = install_standard_health(server, service="worker")
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    stub = _health_stub(channel)
    try:
        await lifecycle.set_serving()
        for service_name in ("", GRPC_HEALTH_SERVICE_NAMES["worker"]):
            response = await stub.Check(health_pb2.HealthCheckRequest(service=service_name))
            assert response.status == health_pb2.HealthCheckResponse.SERVING

        await lifecycle.set_not_serving()
        response = await stub.Check(health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]))
        assert response.status == health_pb2.HealthCheckResponse.NOT_SERVING
    finally:
        await _close_channel_and_stop_server(channel, server)


@pytest.mark.asyncio
async def test_graceful_shutdown_marks_health_not_serving_before_drain() -> None:
    server = grpc.aio.server()
    lifecycle = install_standard_health(server, service="worker")
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    await lifecycle.set_serving()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    stub = _health_stub(channel)
    identity = ServiceRuntimeIdentity(
        environment="local",
        service="worker",
        instance="default",
        runtime_id=UUID("00000000-0000-4000-8000-000000000455"),
        target=ServiceHealthTarget(
            transport="grpc",
            health_service=GRPC_HEALTH_SERVICE_NAMES["worker"],
        ),
    )
    handle = ServiceRuntimeHandle(
        identity=identity,
        health=lifecycle,
        heartbeat_task=None,
        publisher=None,
    )
    drained = asyncio.Event()

    async def _before_stop() -> None:
        response = await stub.Check(health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]))
        assert response.status == health_pb2.HealthCheckResponse.NOT_SERVING
        drained.set()

    shutdown = asyncio.create_task(
        graceful_shutdown(
            server,
            "Worker",
            runtime_handle=handle,
            before_stop=_before_stop,
            grace=0,
        )
    )
    try:
        for _ in range(64):
            await asyncio.sleep(0)
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(shutdown, timeout=_SHUTDOWN_DEADLINE_SECONDS)
        assert drained.is_set()
        with pytest.raises(grpc.aio.AioRpcError) as stopped:
            _ = await stub.Check(
                health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]),
                timeout=0.5,
            )
        assert stopped.value.code() == grpc.StatusCode.UNAVAILABLE
    finally:
        try:
            if not shutdown.done():
                _ = shutdown.cancel()
                with suppress(asyncio.CancelledError):
                    await asyncio.wait_for(shutdown, timeout=_SHUTDOWN_DEADLINE_SECONDS)
        finally:
            await _close_channel_and_stop_server(channel, server)


pytestmark = [pytest.mark.integration, pytest.mark.inproc]

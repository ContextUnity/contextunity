"""Official gRPC health lifecycle and exact public-method boundary."""

from __future__ import annotations

import asyncio
import os
import signal
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager, suppress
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

from tests.integration_inproc.loopback import open_channel, serve_loopback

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
_WORKER_IDENTITY = ServiceRuntimeIdentity(
    environment="local",
    service="worker",
    instance="default",
    runtime_id=UUID("00000000-0000-4000-8000-000000000455"),
    target=ServiceHealthTarget(
        transport="grpc",
        health_service=GRPC_HEALTH_SERVICE_NAMES["worker"],
    ),
)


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


@asynccontextmanager
async def _health_server(
    interceptors: Sequence[grpc.aio.ServerInterceptor] = (),
    handlers: Sequence[grpc.GenericRpcHandler] = (),
) -> AsyncGenerator[tuple[grpc.aio.Server, StandardGrpcHealthLifecycle, grpc.aio.Channel]]:
    """Serve official health on loopback; the lifecycle starts NOT_SERVING."""
    installed: list[tuple[grpc.aio.Server, StandardGrpcHealthLifecycle]] = []

    def register(server: grpc.aio.Server) -> None:
        installed.append((server, install_standard_health(server, service="worker")))
        server.add_generic_rpc_handlers(tuple(handlers))

    async with serve_loopback(register, interceptors=interceptors) as address, open_channel(address) as channel:
        server, lifecycle = installed[0]
        yield server, lifecycle, channel


@pytest.mark.asyncio
async def test_health_and_reflection_admit_without_token_and_lookalikes_deny() -> None:
    interceptor = ServicePermissionInterceptor(
        {},
        service_name="worker",
        posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
    )
    async with (
        asyncio.timeout(_SHUTDOWN_DEADLINE_SECONDS),
        _health_server(interceptors=[interceptor], handlers=[_ExactPathUnaryHandler()]) as (_, lifecycle, channel),
    ):
        await lifecycle.set_serving()
        stub = _health_stub(channel)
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


@pytest.mark.asyncio
async def test_official_health_sets_aggregate_and_exact_named_service() -> None:
    async with asyncio.timeout(_SHUTDOWN_DEADLINE_SECONDS), _health_server() as (_, lifecycle, channel):
        stub = _health_stub(channel)
        await lifecycle.set_serving()
        for service_name in ("", GRPC_HEALTH_SERVICE_NAMES["worker"]):
            response = await stub.Check(health_pb2.HealthCheckRequest(service=service_name))
            assert response.status == health_pb2.HealthCheckResponse.SERVING

        await lifecycle.set_not_serving()
        response = await stub.Check(health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]))
        assert response.status == health_pb2.HealthCheckResponse.NOT_SERVING


async def _raise_sigterm() -> None:
    """Deliver SIGTERM once the shutdown task has had turns to install its handler."""
    for _ in range(64):
        await asyncio.sleep(0)
    os.kill(os.getpid(), signal.SIGTERM)


async def _cancel_unfinished(shutdown: asyncio.Task[None]) -> None:
    if not shutdown.done():
        _ = shutdown.cancel()
        with suppress(asyncio.CancelledError):
            await asyncio.wait_for(shutdown, timeout=_SHUTDOWN_DEADLINE_SECONDS)


@pytest.mark.asyncio
async def test_graceful_shutdown_marks_health_not_serving_before_drain() -> None:
    async with (
        asyncio.timeout(_SHUTDOWN_DEADLINE_SECONDS * 3),
        _health_server() as (server, lifecycle, channel),
    ):
        await lifecycle.set_serving()
        stub = _health_stub(channel)
        handle = ServiceRuntimeHandle(identity=_WORKER_IDENTITY, health=lifecycle, heartbeat_task=None, publisher=None)
        drained = asyncio.Event()

        async def _before_stop() -> None:
            response = await stub.Check(health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]))
            assert response.status == health_pb2.HealthCheckResponse.NOT_SERVING
            drained.set()

        shutdown = asyncio.create_task(
            graceful_shutdown(server, "Worker", runtime_handle=handle, before_stop=_before_stop, grace=0)
        )
        try:
            await _raise_sigterm()
            await asyncio.wait_for(shutdown, timeout=_SHUTDOWN_DEADLINE_SECONDS)
            assert drained.is_set()
            with pytest.raises(grpc.aio.AioRpcError) as stopped:
                _ = await stub.Check(
                    health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES["worker"]),
                    timeout=0.5,
                )
            assert stopped.value.code() == grpc.StatusCode.UNAVAILABLE
        finally:
            await _cancel_unfinished(shutdown)


pytestmark = [pytest.mark.integration, pytest.mark.inproc]

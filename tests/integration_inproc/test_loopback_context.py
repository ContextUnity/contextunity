"""Loopback context failure and exit contracts: bind errors surface, open streams do not block exit."""

from __future__ import annotations

import asyncio
import socket

import grpc
import pytest
from contextunity.core.service_health.grpc import install_standard_health
from grpc_health.v1 import health_pb2

from tests.integration_inproc.loopback import open_channel, serve_loopback

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _register_health(server: grpc.aio.Server) -> None:
    _ = install_standard_health(server, service="worker")


def _health_request(
    channel: grpc.aio.Channel,
) -> grpc.aio.UnaryUnaryMultiCallable[health_pb2.HealthCheckRequest, object]:
    return channel.unary_unary(
        "/grpc.health.v1.Health/Check",
        request_serializer=health_pb2.HealthCheckRequest.SerializeToString,
        response_deserializer=health_pb2.HealthCheckResponse.FromString,
    )


def _health_watch(
    channel: grpc.aio.Channel,
) -> grpc.aio.UnaryStreamMultiCallable[health_pb2.HealthCheckRequest, object]:
    return channel.unary_stream(
        "/grpc.health.v1.Health/Watch",
        request_serializer=health_pb2.HealthCheckRequest.SerializeToString,
        response_deserializer=health_pb2.HealthCheckResponse.FromString,
    )


@pytest.mark.asyncio
async def test_secure_port_bind_failure_surfaces_and_leaves_nothing_serving() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupant:
        occupant.bind(("127.0.0.1", 0))
        occupant.listen()
        endpoint = f"127.0.0.1:{occupant.getsockname()[1]}"
        with pytest.raises(RuntimeError, match="Failed to bind"):
            async with serve_loopback(_register_health, credentials=grpc.local_server_credentials(), endpoint=endpoint):
                pytest.fail("served on an occupied port")

    async with open_channel(endpoint) as channel:
        with pytest.raises(grpc.aio.AioRpcError) as refused:
            await _health_request(channel)(health_pb2.HealthCheckRequest(), timeout=2)
    assert refused.value.code() == grpc.StatusCode.UNAVAILABLE


@pytest.mark.asyncio
async def test_exit_cancels_an_open_watch_stream() -> None:
    async with asyncio.timeout(5):
        serving = serve_loopback(_register_health)
        async with open_channel(await serving.__aenter__()) as channel:
            watch = _health_watch(channel)(health_pb2.HealthCheckRequest())
            _ = await watch.read()
            await serving.__aexit__(None, None, None)
            assert await watch.code() != grpc.StatusCode.OK

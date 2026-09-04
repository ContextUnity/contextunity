"""Real gRPC transport coverage for Router interceptor authentication."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import grpc
import pytest
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ContextToken, PlatformBound
from contextunity.router.core.config import RouterConfig
from contextunity.router.service.interceptors import RouterPermissionInterceptor

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_SECRET = "platform-secret"
_EXECUTE_AGENT_PATH = "/contextunity.router.RouterService/ExecuteAgent"


def _router_config() -> RouterConfig:
    return RouterConfig(
        local_mode=True,
        shield_url="shield:50054",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
    )


def _signed_token(*, permissions: tuple[str, ...]) -> str:
    token = ContextToken(
        token_id="platform-operator",
        project_binding=PlatformBound(),
        permissions=permissions,
    )
    return serialize_token(token, backend=HmacBackend("platform", _PLATFORM_SECRET))


@asynccontextmanager
async def _router_interceptor_channel() -> AsyncGenerator[tuple[grpc.aio.Channel, list[bytes]]]:
    received_requests: list[bytes] = []
    interceptor = RouterPermissionInterceptor(shield_url="shield:50054", config=_router_config())

    async def accepted_handler(
        request: bytes,
        _context: grpc.aio.ServicerContext[bytes, bytes],
    ) -> bytes:
        received_requests.append(request)
        return b"accepted"

    server = grpc.aio.server(interceptors=[interceptor])
    server.add_generic_rpc_handlers(
        (
            grpc.method_handlers_generic_handler(
                "contextunity.router.RouterService",
                {
                    "ExecuteAgent": grpc.unary_unary_rpc_method_handler(
                        accepted_handler,
                        request_deserializer=bytes,
                        response_serializer=bytes,
                    )
                },
            ),
        )
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    try:
        yield channel, received_requests
    finally:
        await channel.close()
        await server.stop(None)


async def _execute_agent(
    channel: grpc.aio.Channel,
    metadata: grpc.aio.Metadata | tuple[tuple[str, str], ...] | None = None,
) -> bytes:
    call = channel.unary_unary(
        _EXECUTE_AGENT_PATH,
        request_serializer=bytes,
        response_deserializer=bytes,
    )
    return await call(b"request", metadata=metadata)


@pytest.mark.asyncio
@pytest.mark.parametrize("use_aio_metadata", [False, True], ids=["tuple", "grpc-aio"])
async def test_router_interceptor_admits_signed_platform_operator(
    use_aio_metadata: bool,
) -> None:
    token = _signed_token(permissions=(Permissions.ROUTER_EXECUTE,))
    metadata: grpc.aio.Metadata | tuple[tuple[str, str], ...]
    if use_aio_metadata:
        metadata = grpc.aio.Metadata(("authorization", f"Bearer {token}"))
    else:
        metadata = (("authorization", f"Bearer {token}"),)

    async with _router_interceptor_channel() as (channel, received_requests):
        response = await _execute_agent(channel, metadata)

    assert response == b"accepted"
    assert received_requests == [b"request"]


@pytest.mark.asyncio
async def test_router_interceptor_rejects_missing_authorization_metadata() -> None:
    async with _router_interceptor_channel() as (channel, received_requests):
        with pytest.raises(grpc.aio.AioRpcError) as exc_info:
            await _execute_agent(channel)

    assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED
    assert received_requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_token", ["not-a-token", "tampered-hmac"], ids=["malformed", "invalid-hmac"])
async def test_router_interceptor_rejects_malformed_or_invalid_hmac(
    invalid_token: str,
) -> None:
    token = invalid_token
    if invalid_token == "tampered-hmac":
        signed_prefix, separator, signature = _signed_token(permissions=(Permissions.ROUTER_EXECUTE,)).rpartition(".")
        assert separator == "."
        replacement = "A" if signature[0] != "A" else "B"
        token = f"{signed_prefix}.{replacement}{signature[1:]}"

    async with _router_interceptor_channel() as (channel, received_requests):
        with pytest.raises(grpc.aio.AioRpcError) as exc_info:
            await _execute_agent(channel, (("authorization", f"Bearer {token}"),))

    assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED
    assert received_requests == []


@pytest.mark.asyncio
async def test_router_interceptor_rejects_signed_token_without_execute_permission() -> None:
    token = _signed_token(permissions=(Permissions.ROUTER_INTROSPECT,))

    async with _router_interceptor_channel() as (channel, received_requests):
        with pytest.raises(grpc.aio.AioRpcError) as exc_info:
            await _execute_agent(channel, (("authorization", f"Bearer {token}"),))

    assert exc_info.value.code() == grpc.StatusCode.PERMISSION_DENIED
    assert received_requests == []

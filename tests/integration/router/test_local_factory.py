"""Real local Router factory composition proof."""

from __future__ import annotations

import contextlib
import socket

import grpc
import pytest
from contextunity.core import (
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    router_pb2_grpc,
)
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.tokens import ProjectBound
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config import get_core_config as get_router_config


def _ephemeral_port() -> int:
    """Reserve a loopback port without colliding with the local default."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _assert_local_router_on_configured_loopback(
    monkeypatch: pytest.MonkeyPatch,
    config: RouterConfig | None,
    shield_url: str,
    expects_dispatcher_readiness: bool,
) -> None:
    """Exercise the production local Router factory through its gRPC boundary."""
    from contextunity.router.service.local import create_local_router

    project_id = "router-local-factory"
    if config is None:
        config = get_router_config()
    port = _ephemeral_port()
    monkeypatch.setattr(config, "port", port)
    monkeypatch.setattr(config, "shield_url", shield_url)
    signer = HmacBackend(project_id, "bootstrap-secret")
    set_signing_backend(signer)

    server = await create_local_router()
    await server.start()
    try:
        token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=(Permissions.ROUTER_INTROSPECT,),
            project_binding=ProjectBound(project_id),
            allowed_tenants=("router-local",),
            ttl_s=60.0,
        )
        metadata = create_grpc_metadata_with_token(token, backend=signer)
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            await channel.channel_ready()
            rpc = router_pb2_grpc.RouterServiceStub(channel).IntrospectRegistrations
            if expects_dispatcher_readiness:
                response = await rpc(
                    ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                    metadata=metadata,
                )
                assert ContextUnit.from_protobuf(response).payload == {"projects": []}
            else:
                with pytest.raises(grpc.aio.AioRpcError) as raised:
                    await rpc(
                        ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                        metadata=metadata,
                    )
                assert raised.value.code() is grpc.StatusCode.UNAUTHENTICATED
    finally:
        await server.stop(grace=0)
        reset_signing_backend()


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_create_local_router_serves_registered_dispatcher_on_configured_loopback(
    monkeypatch: pytest.MonkeyPatch,
    live_router_config: RouterConfig,
) -> None:
    """The local factory requires live Redis revocation for a ready dispatcher."""
    await _assert_local_router_on_configured_loopback(
        monkeypatch=monkeypatch,
        config=live_router_config,
        shield_url="",
        expects_dispatcher_readiness=True,
    )


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_create_local_router_fails_closed_when_shield_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The local factory remains hermetic when its unavailable Shield rejects the request."""
    await _assert_local_router_on_configured_loopback(
        monkeypatch=monkeypatch,
        config=None,
        shield_url="http://127.0.0.1:65535",
        expects_dispatcher_readiness=False,
    )

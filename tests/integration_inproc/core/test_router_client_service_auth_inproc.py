"""Real loopback RouterClient service-auth transport seam."""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.router import RouterClient
from contextunity.core.signing import HmacBackend, SessionTokenBackend
from contextunity.core.token_utils.serialization import verify_token_string
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload


class _MetadataRouter:
    """Loopback Router service that records client authorization metadata."""

    def __init__(self) -> None:
        self.authorizations: tuple[str | bytes, ...] = ()

    async def execute_agent(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        _ = request
        metadata = context.invocation_metadata()
        self.authorizations = tuple(value for key, value in (metadata or ()) if key == "authorization")
        return ContextUnit(payload={"status": "ok"}).to_protobuf(contextunit_pb2)


@asynccontextmanager
async def _router_endpoint() -> AsyncGenerator[tuple[str, _MetadataRouter]]:
    servicer = _MetadataRouter()
    server = grpc.aio.server()
    server.add_generic_rpc_handlers(
        (
            grpc.method_handlers_generic_handler(
                "contextunity.router.RouterService",
                {
                    "ExecuteAgent": grpc.unary_unary_rpc_method_handler(
                        servicer.execute_agent,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    )
                },
            ),
        )
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}", servicer
    finally:
        await server.stop(None)


async def _execute(client: RouterClient) -> ContextUnitPayload:
    try:
        return await client.execute_agent("worker-graph", {"input": "value"})
    finally:
        await client.close()


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_router_client_uses_injected_hmac_or_session_authority() -> None:
    hmac = HmacBackend("worker-project", "worker-secret")
    worker_token = ContextToken(
        token_id="worker-service",
        project_binding=ProjectBound("worker-project"),
        permissions=(Permissions.ROUTER_EXECUTE,),
        allowed_tenants=("tenant-a",),
    )
    session = SessionTokenBackend(
        project_id="worker-project",
        session_token="shield-issued-session",
        kid="shield-kid",
        expires_at=time.time() + 3600,
        shield_url="shield:50054",
    )

    async with _router_endpoint() as (endpoint, servicer):
        assert await _execute(RouterClient(host=endpoint, token=worker_token, auth_backend=hmac)) == {"status": "ok"}
        hmac_value = servicer.authorizations[0]
        assert isinstance(hmac_value, str)
        verified = verify_token_string(hmac_value, hmac)
        assert verified == worker_token

        assert await _execute(RouterClient(host=endpoint, auth_backend=session)) == {"status": "ok"}
        assert servicer.authorizations == ("Bearer shield-issued-session",)

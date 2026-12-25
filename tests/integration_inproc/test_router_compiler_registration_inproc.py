"""Public RegisterManifest rejection of root tools before graph compilation."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2, router_pb2_grpc
from contextunity.core.types import ContextUnitPayload
from contextunity.router.modules.models.pricing import get_default_model

from tests.integration_inproc.loopback import open_channel, serve_loopback

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@asynccontextmanager
async def _public_router_address() -> AsyncGenerator[str]:
    """Run the production router service behind its public grpc method."""
    from contextunity.router.service.dispatcher_service import DispatcherService

    async with serve_loopback(
        lambda server: router_pb2_grpc.add_RouterServiceServicer_to_server(DispatcherService(), server)
    ) as address:
        yield address


def _root_tools_bundle() -> ContextUnitPayload:
    return {
        "project_id": "tenant_a",
        "allowed_tenants": ["tenant_a"],
        "tools": [],
        "default_graph": "main",
        "graph": {
            "main": {
                "nodes": [{"name": "process", "type": "llm", "model": get_default_model()}],
                "edges": [
                    {"from_node": "__start__", "to_node": "process"},
                    {"from_node": "process", "to_node": "__end__"},
                ],
            }
        },
    }


class TestBlackboardCompilerSecurity:
    """The public registration seam fails closed."""

    @pytest.mark.asyncio
    @pytest.mark.inproc
    async def test_public_register_manifest_rejects_root_tools_before_graph_compilation(
        self,
    ) -> None:
        async with _public_router_address() as address:
            async with open_channel(address) as channel:
                register = channel.unary_unary(
                    "/contextunity.router.RouterService/RegisterManifest",
                    request_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    response_deserializer=contextunit_pb2.ContextUnit.FromString,
                )
                request = ContextUnit(payload={"bundle": _root_tools_bundle()}).to_protobuf(contextunit_pb2)
                with pytest.raises(grpc.aio.AioRpcError) as error:
                    await register(request)

        assert error.value.code() is grpc.StatusCode.PERMISSION_DENIED

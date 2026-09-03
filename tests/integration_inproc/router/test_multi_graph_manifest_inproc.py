"""Public multi-graph Router registration over a localhost gRPC boundary."""

from __future__ import annotations

from collections.abc import Callable

import grpc
import pytest
from contextunity.core import (
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict
from contextunity.router.core.config import RouterConfig

from tests.integration_inproc.router_registration_push_support import (
    registration_router_config,
    registration_server,
    registration_signing_backend,
)

_PROJECT_ID = "multi-graph-manifest-project"
_TENANT_ID = "multi-graph-manifest-tenant"
_FIXTURES = (registration_router_config, registration_signing_backend)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_register_manifest_reads_back_each_declared_graph(
    registration_router_config: RouterConfig,
    registration_signing_backend: Callable[[str], None],
) -> None:
    """The public RegisterManifest RPC registers and exposes every declared graph."""
    bundle: JsonDict = {
        "project_id": _PROJECT_ID,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": "matcher",
        "graph": {
            "matcher": {"builtin": "dispatcher"},
            "gardener": {"builtin": "dispatcher"},
        },
        "policy": {},
    }
    registration_signing_backend(_PROJECT_ID)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(
            Permissions.register(_PROJECT_ID),
            Permissions.ROUTER_INTROSPECT,
            Permissions.introspect(_PROJECT_ID),
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="multi-graph-registration-test",
        ttl_s=60.0,
    )
    metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend())

    async with registration_server(registration_router_config) as address:
        async with grpc.aio.insecure_channel(address) as channel:
            client = router_pb2_grpc.RouterServiceStub(channel)
            registered = ContextUnit.from_protobuf(
                await client.RegisterManifest(
                    ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2), metadata=metadata
                )
            ).payload
            readback = ContextUnit.from_protobuf(
                await client.IntrospectRegistrations(
                    ContextUnit(payload={"project_id": _PROJECT_ID}).to_protobuf(contextunit_pb2), metadata=metadata
                )
            ).payload

    assert get_str(registered, "status") == "ok"
    assert get_str(registered, "graph") == "matcher"
    projects = get_json_dict_list(readback, "projects")
    assert len(projects) == 1
    assert get_json_dict(projects[0], "graphs") == {
        "matcher": {"name": "matcher", "source": "builtin:dispatcher", "default": True},
        "gardener": {"name": "gardener", "source": "builtin:dispatcher"},
    }

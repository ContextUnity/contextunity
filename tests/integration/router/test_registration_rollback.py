"""Public registration rollback contracts."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    router_pb2_grpc,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict
from contextunity.router.core.config import RouterConfig

from .registration_support import registration_server
from .test_register_manifest_foreign_project import delete_registration_keys


@pytest.fixture(autouse=True)
def registration_signing_backend(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("CU_PLATFORM_SECRET", "bootstrap-secret")
    try:
        yield
    finally:
        reset_signing_backend()


def _metadata(project_id: str, tenant_id: str, signer: HmacBackend) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(
            Permissions.register(project_id),
            Permissions.ROUTER_INTROSPECT,
            Permissions.introspect(project_id),
        ),
        project_binding=ProjectBound(project_id),
        allowed_tenants=(tenant_id,),
        user_id="manifest-rollback-test",
        ttl_s=60.0,
    )
    return create_grpc_metadata_with_token(token, backend=signer)


def _bundle(project_id: str, tenant_id: str, graph: JsonDict) -> JsonDict:
    return {
        "project_id": project_id,
        "allowed_tenants": [tenant_id],
        "default_graph": next(iter(graph)),
        "graph": graph,
        "policy": {},
    }


async def _read_graphs(
    channel: grpc.aio.Channel,
    *,
    project_id: str,
    metadata: GrpcMetadata,
) -> JsonDict:
    client = router_pb2_grpc.RouterServiceStub(channel)
    response = await client.IntrospectRegistrations(
        ContextUnit(payload={"project_id": project_id}).to_protobuf(contextunit_pb2),
        metadata=metadata,
    )
    projects = get_json_dict_list(ContextUnit.from_protobuf(response).payload, "projects")
    assert len(projects) == 1
    return get_json_dict(projects[0], "graphs")


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_register_manifest_rolls_back_partial_two_graph_compilation_and_reads_back_prior(
    live_router_config: RouterConfig,
) -> None:
    """A later graph compilation error restores the previous public registration."""
    project_id = f"manifest-rollback-{uuid.uuid4().hex}"
    tenant_id = f"tenant-{uuid.uuid4().hex}"
    signer = HmacBackend(project_id, "bootstrap-secret")
    set_signing_backend(signer)
    metadata = _metadata(project_id, tenant_id, signer)
    baseline_bundle = _bundle(project_id, tenant_id, {"baseline": {"builtin": "dispatcher"}})
    failed_bundle = _bundle(
        project_id,
        tenant_id,
        {
            "replacement": {"builtin": "dispatcher"},
            "broken": {"template": "yaml:not-a-real-template"},
        },
    )

    try:
        async with registration_server(live_router_config) as address:
            async with grpc.aio.insecure_channel(address) as channel:
                client = router_pb2_grpc.RouterServiceStub(channel)
                await client.RegisterManifest(
                    ContextUnit(payload={"bundle": baseline_bundle}).to_protobuf(contextunit_pb2),
                    metadata=metadata,
                )
                baseline = await _read_graphs(channel, project_id=project_id, metadata=metadata)
                with pytest.raises(grpc.aio.AioRpcError):
                    await client.RegisterManifest(
                        ContextUnit(payload={"bundle": failed_bundle}).to_protobuf(contextunit_pb2),
                        metadata=metadata,
                    )
                readback = await _read_graphs(channel, project_id=project_id, metadata=metadata)
    finally:
        await delete_registration_keys(live_router_config.redis.url, project_id)

    assert readback == baseline

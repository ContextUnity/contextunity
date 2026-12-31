"""Public registration authorization contracts."""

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
from contextunity.router.core.config import get_core_config as get_router_config
from contextunity.router.service.registration_redis import (
    AsyncRegistrationRedisClient,
    RegistrationRedisStore,
)

from .registration_support import registration_server


async def delete_registration_keys(redis_url: str, project_id: str) -> None:
    """Remove every Redis key that RegisterManifest wrote for one test project."""
    client = AsyncRegistrationRedisClient(redis_url)
    try:
        key = RegistrationRedisStore(client).project_key(project_id)
        _ = await client.delete(key, f"{key}:hash", f"{key}:sidecar")
    finally:
        await client.aclose()


@pytest.fixture(autouse=True)
def registration_signing_backend(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("CU_PLATFORM_SECRET", "bootstrap-secret")
    try:
        yield
    finally:
        reset_signing_backend()


def _bundle(project_id: str, tenant_id: str) -> JsonDict:
    return {
        "project_id": project_id,
        "allowed_tenants": [tenant_id],
        "default_graph": "baseline",
        "graph": {"baseline": {"builtin": "dispatcher"}},
        "policy": {},
    }


def _metadata(*, project_id: str, tenant_ids: tuple[str, ...], signer: HmacBackend) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(
            Permissions.register(project_id),
            Permissions.ROUTER_INTROSPECT,
            Permissions.introspect(project_id),
        ),
        project_binding=ProjectBound(project_id),
        allowed_tenants=tenant_ids,
        user_id="manifest-authorization-test",
        ttl_s=60.0,
    )
    return create_grpc_metadata_with_token(token, backend=signer)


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
@pytest.mark.parametrize("mismatch", ["project", "tenant"])
async def test_register_manifest_rejects_foreign_project_or_tenant_without_mutating(
    mismatch: str,
) -> None:
    """Denied tenant/project credentials cannot overwrite a public registration."""
    project_id = f"manifest-auth-{uuid.uuid4().hex}"
    tenant_id = f"tenant-{uuid.uuid4().hex}"
    signer = HmacBackend(project_id, "bootstrap-secret")
    set_signing_backend(signer)
    valid_metadata = _metadata(project_id=project_id, tenant_ids=(tenant_id,), signer=signer)
    denied_metadata = _metadata(
        project_id=(f"other-{project_id}" if mismatch == "project" else project_id),
        tenant_ids=((f"other-{tenant_id}",) if mismatch == "tenant" else (tenant_id,)),
        signer=signer,
    )
    bundle = _bundle(project_id, tenant_id)

    config = get_router_config()
    try:
        async with registration_server(config) as address:
            async with grpc.aio.insecure_channel(address) as channel:
                client = router_pb2_grpc.RouterServiceStub(channel)
                await client.RegisterManifest(
                    ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2),
                    metadata=valid_metadata,
                )
                baseline = await _read_graphs(channel, project_id=project_id, metadata=valid_metadata)
                with pytest.raises(grpc.aio.AioRpcError) as exc:
                    await client.RegisterManifest(
                        ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2),
                        metadata=denied_metadata,
                    )
                readback = await _read_graphs(channel, project_id=project_id, metadata=valid_metadata)
    finally:
        await delete_registration_keys(config.redis.url, project_id)

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED
    assert readback == baseline

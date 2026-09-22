"""Typed public gRPC harness for Router manifest-registration seams."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager

import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.sdk.payload import get_str
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.router.core.config import RouterConfig, get_core_config, reset_core_config
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.interceptors import RouterPermissionInterceptor


@pytest.fixture
def live_router_config(monkeypatch: pytest.MonkeyPatch) -> Iterator[RouterConfig]:
    """Resolve a fresh Router config against the required live Redis gate."""
    test_redis_url = os.environ.get("CU_TEST_REDIS_URL")
    if not test_redis_url:
        pytest.fail("CU_TEST_REDIS_URL is required for Router live Redis revocation tests")

    monkeypatch.setenv("CU_PLATFORM_SECRET", "bootstrap-secret")
    reset_core_config()
    try:
        config = get_core_config()
        if not config.redis.enabled:
            pytest.fail("Router live tests require REDIS_ENABLED=1 for token revocation")
        if config.redis.url != test_redis_url:
            pytest.fail("Router live tests require REDIS_URL to match CU_TEST_REDIS_URL")
        yield config
    finally:
        reset_core_config()


@asynccontextmanager
async def registration_server(config: RouterConfig) -> AsyncGenerator[str]:
    """Serve the production Router registration endpoint over grpc.aio."""
    server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=config)])
    router_pb2_grpc.add_RouterServiceServicer_to_server(DispatcherService(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


class RegistrationClient:
    """Registration client that mints only the capability needed by the RPC."""

    def __init__(self, address: str, token_builder: TokenBuilder) -> None:
        self._channel = grpc.aio.insecure_channel(address)
        self._stub = router_pb2_grpc.RouterServiceStub(self._channel)
        self._token_builder = token_builder

    async def close(self) -> None:
        await self._channel.close()

    async def register(
        self,
        bundle: JsonDict,
        *,
        include_token: bool = True,
        token_project_id: str | None = None,
    ) -> ContextUnitPayload:
        project_id = get_str(bundle, "project_id")
        assert project_id
        tenant_ids = _tenant_ids(bundle)
        request = ContextUnit(payload={"bundle": bundle}, provenance=["test:public-register-manifest"])
        if include_token:
            token = self._token(
                project_id=token_project_id or project_id,
                tenant_ids=tenant_ids,
            )
            response = await self._stub.RegisterManifest(
                request.to_protobuf(contextunit_pb2),
                metadata=create_grpc_metadata_with_token(token, backend=get_signing_backend()),
            )
        else:
            response = await self._stub.RegisterManifest(request.to_protobuf(contextunit_pb2))
        return ContextUnit.from_protobuf(response).payload

    def _token(self, *, project_id: str, tenant_ids: tuple[str, ...]) -> ContextToken:
        return self._token_builder.mint_root(
            user_ctx={},
            permissions=(f"tools:register:{project_id}",),
            project_binding=ProjectBound(project_id),
            allowed_tenants=tenant_ids,
            user_id="registration-test-user",
            ttl_s=60.0,
        )


def _tenant_ids(bundle: JsonDict) -> tuple[str, ...]:
    tenants = bundle.get("allowed_tenants")
    assert isinstance(tenants, list)
    tenant_ids = tuple(tenant for tenant in tenants if isinstance(tenant, str))
    assert len(tenant_ids) == len(tenants)
    return tenant_ids

"""Shared public gRPC harness for Router manifest-registration lanes."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Iterator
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
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import (
    HmacBackend,
    reset_signing_backend,
    set_signing_backend,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.router.core.config import RouterConfig
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.interceptors import RouterPermissionInterceptor

_PROJECT_ID = "registration-push-project"
_TENANT_ID = "registration-push-tenant"
_GRAPH_KEY = "registration-push-graph"
_PLATFORM_SECRET = "bootstrap-secret"


def registration_bundle(*, project_id: str = _PROJECT_ID) -> JsonDict:
    """Build the public registration bundle used by both integration lanes."""
    return {
        "project_id": project_id,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": _GRAPH_KEY,
        "graph": {
            _GRAPH_KEY: {
                "builtin": "dispatcher",
                "router_callbacks": ["allowed_node"],
                "config": {
                    "federated_tools": [
                        {
                            "name": "medical_lookup",
                            "type": "bidi",
                            "description": "Read tenant-scoped medical records",
                            "config": {"graph_key": _GRAPH_KEY},
                        }
                    ]
                },
            }
        },
        "policy": {"allowed_tools": ["medical_lookup"]},
    }


@pytest.fixture
def token_builder() -> TokenBuilder:
    """Mint capability tokens through the generated Router gRPC client."""
    return TokenBuilder()


@pytest.fixture
def registration_signing_backend(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    """Bind a registration project while restoring the caller's backend."""
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    try:
        previous_backend = get_signing_backend()
    except ConfigurationError:
        previous_backend = None

    def configure(project_id: str) -> None:
        set_signing_backend(HmacBackend(project_id, _PLATFORM_SECRET))

    try:
        yield configure
    finally:
        if previous_backend is None:
            reset_signing_backend()
        else:
            set_signing_backend(previous_backend)


@pytest.fixture
def registration_router_config(
    router_permission_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> RouterConfig:
    """Align the root in-process interceptor with this harness's HMAC key."""
    monkeypatch.setattr(router_permission_config.security, "platform_secret", _PLATFORM_SECRET)
    return router_permission_config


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
    """Generated Router client with only the RegisterManifest capability."""

    def __init__(self, address: str, token_builder: TokenBuilder) -> None:
        self._channel = grpc.aio.insecure_channel(address)
        self._stub = router_pb2_grpc.RouterServiceStub(self._channel)
        self._token_builder = token_builder

    async def close(self) -> None:
        """Close the generated gRPC channel."""
        await self._channel.close()

    async def register(
        self,
        bundle: JsonDict,
        *,
        include_token: bool = True,
        token_project_id: str | None = None,
    ) -> ContextUnitPayload:
        """Register a bundle through the generated public gRPC stub."""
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

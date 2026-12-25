"""Real gRPC contracts for Brain permission interception."""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Generator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Protocol, TypeGuard, runtime_checkable

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.helpers import validate_tenant_access, validate_token_for_read
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.core import ContextToken, brain_pb2_grpc, contextunit_pb2
from contextunity.core.authz import get_auth_context
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.narrowing import object_attr
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound
from grpc_health.v1 import health, health_pb2, health_pb2_grpc

from tests.integration_inproc.loopback import open_channel, serve_loopback

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_ID = "platform"
_PLATFORM_SECRET = "brain-interceptor-local-platform-secret"


@runtime_checkable
class _HealthRegistrar(Protocol):
    def __call__(self, servicer: health.HealthServicer, server: grpc.aio.Server) -> None: ...


@runtime_checkable
class _HealthCheckStub(Protocol):
    async def Check(
        self,
        request: health_pb2.HealthCheckRequest,
        *,
        timeout: float | None = None,
    ) -> health_pb2.HealthCheckResponse: ...


def health_stub(channel: grpc.aio.Channel) -> _HealthCheckStub:
    candidate: object = health_pb2_grpc.HealthStub(channel)
    if not isinstance(candidate, _HealthCheckStub):
        raise TypeError("official gRPC health stub does not satisfy Check contract")
    return candidate


async def read_blackboard(
    request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
) -> contextunit_pb2.ContextUnit:
    del request, context
    return contextunit_pb2.ContextUnit()


async def reflect_standard_request(
    request_iterator: AsyncIterator[bytes], context: grpc.ServicerContext
) -> AsyncGenerator[bytes, None]:
    del context
    async for request in request_iterator:
        yield request


@dataclass(frozen=True)
class _AuthenticationScenario:
    name: str
    permissions: tuple[str, ...] | None
    project_id: str
    signer_secret: str
    expired: bool
    expected_status: grpc.StatusCode
    allowed_tenants: tuple[str, ...] = ("tenant-a",)
    rpc_name: str = "ReadBlackboard"
    tenant_to_assert: str | None = None


@pytest.fixture
def brain_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="brain-interceptor-test-v1"),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _unary_handler(
    behavior: Callable[[contextunit_pb2.ContextUnit, grpc.ServicerContext], Awaitable[contextunit_pb2.ContextUnit]],
) -> grpc.RpcMethodHandler[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit]:
    return grpc.unary_unary_rpc_method_handler(
        behavior,
        request_deserializer=contextunit_pb2.ContextUnit.FromString,
        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
    )


def _brain_handlers(tenant_to_assert: str | None) -> grpc.GenericRpcHandler:
    async def list_tenants(
        request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        validate_token_for_read(request, None, context, required_permission=Permissions.ADMIN_READ)
        auth_context = get_auth_context()
        assert auth_context is not None
        if tenant_to_assert is not None:
            validate_tenant_access(auth_context.token, tenant_to_assert, context)
        return contextunit_pb2.ContextUnit()

    return grpc.method_handlers_generic_handler(
        "contextunity.brain.BrainService",
        {"ReadBlackboard": _unary_handler(read_blackboard), "ListTenants": _unary_handler(list_tenants)},
    )


def _register_standard_services(server: grpc.aio.Server) -> None:
    health_servicer = health.HealthServicer()
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    health_registrar = object_attr(health_pb2_grpc, "add_HealthServicer_to_server")
    if not isinstance(health_registrar, _HealthRegistrar):
        raise TypeError("official gRPC health registrar has an invalid contract")
    health_registrar(health_servicer, server)
    reflection = grpc.stream_stream_rpc_method_handler(
        reflect_standard_request, request_deserializer=bytes, response_serializer=bytes
    )
    server.add_generic_rpc_handlers(
        (
            grpc.method_handlers_generic_handler(
                "grpc.reflection.v1.ServerReflection", {"ServerReflectionInfo": reflection}
            ),
        )
    )


@asynccontextmanager
async def intercepted_channel(
    config: BrainConfig, tenant_to_assert: str | None = None
) -> AsyncGenerator[grpc.aio.Channel]:
    """Serve generic Brain, health, and reflection handlers behind the real interceptor."""

    def register(server: grpc.aio.Server) -> None:
        server.add_generic_rpc_handlers((_brain_handlers(tenant_to_assert),))
        _register_standard_services(server)

    interceptor = BrainPermissionInterceptor(shield_url="", config=config)
    async with serve_loopback(register, interceptors=[interceptor]) as address, open_channel(address) as channel:
        yield channel


def metadata_for(scenario: _AuthenticationScenario) -> GrpcMetadata:
    if scenario.permissions is None:
        return ()
    token = ContextToken(
        token_id=f"brain-interceptor-{scenario.name}",
        project_binding=ProjectBound(scenario.project_id),
        permissions=scenario.permissions,
        allowed_tenants=scenario.allowed_tenants,
        exp_unix=time.time() - 1 if scenario.expired else None,
    )
    return HmacBackend(_PLATFORM_ID, scenario.signer_secret).create_grpc_metadata(token)


def is_awaitable_contextunit_call(
    call: object,
) -> TypeGuard[Awaitable[contextunit_pb2.ContextUnit]]:
    return isinstance(call, Awaitable)


@pytest.mark.parametrize(
    "scenario",
    (
        _AuthenticationScenario(
            name="local-platform-hmac-valid",
            permissions=(Permissions.MEMORY_READ,),
            project_id=_PLATFORM_ID,
            signer_secret=_PLATFORM_SECRET,
            expired=False,
            expected_status=grpc.StatusCode.OK,
        ),
        _AuthenticationScenario(
            name="missing-token",
            permissions=None,
            project_id=_PLATFORM_ID,
            signer_secret=_PLATFORM_SECRET,
            expired=False,
            expected_status=grpc.StatusCode.UNAUTHENTICATED,
        ),
        _AuthenticationScenario(
            name="tenant-grant",
            permissions=(Permissions.ADMIN_READ,),
            project_id=_PLATFORM_ID,
            signer_secret=_PLATFORM_SECRET,
            expired=False,
            expected_status=grpc.StatusCode.OK,
            rpc_name="ListTenants",
            tenant_to_assert="tenant-a",
        ),
        _AuthenticationScenario(
            name="admin-all-empty-tenant-bypass",
            permissions=(Permissions.ADMIN_ALL,),
            project_id=_PLATFORM_ID,
            signer_secret=_PLATFORM_SECRET,
            expired=False,
            expected_status=grpc.StatusCode.OK,
            allowed_tenants=(),
            rpc_name="ListTenants",
            tenant_to_assert="tenant-b",
        ),
        _AuthenticationScenario(
            name="missing-permission",
            permissions=(Permissions.BRAIN_READ,),
            project_id=_PLATFORM_ID,
            signer_secret=_PLATFORM_SECRET,
            expired=False,
            expected_status=grpc.StatusCode.PERMISSION_DENIED,
        ),
        _AuthenticationScenario(
            name="invalid-signature",
            permissions=(Permissions.MEMORY_READ,),
            project_id=_PLATFORM_ID,
            signer_secret="wrong-local-platform-secret",
            expired=False,
            expected_status=grpc.StatusCode.UNAUTHENTICATED,
        ),
        _AuthenticationScenario(
            name="expired-token",
            permissions=(Permissions.MEMORY_READ,),
            project_id=_PLATFORM_ID,
            signer_secret=_PLATFORM_SECRET,
            expired=True,
            expected_status=grpc.StatusCode.UNAUTHENTICATED,
        ),
        _AuthenticationScenario(
            name="project-binding-mismatch",
            permissions=(Permissions.MEMORY_READ,),
            project_id="other-project",
            signer_secret=_PLATFORM_SECRET,
            expired=False,
            expected_status=grpc.StatusCode.UNAUTHENTICATED,
        ),
    ),
    ids=lambda scenario: scenario.name,
)
@pytest.mark.asyncio
async def test_generated_stub_enforces_signed_authentication_matrix(
    brain_config: BrainConfig, scenario: _AuthenticationScenario
) -> None:
    async with intercepted_channel(brain_config, scenario.tenant_to_assert) as channel:
        generated_stub = brain_pb2_grpc.BrainServiceStub(channel)
        if scenario.expected_status is grpc.StatusCode.OK:
            if scenario.rpc_name == "ListTenants":
                call = generated_stub.ListTenants(
                    contextunit_pb2.ContextUnit(), metadata=metadata_for(scenario), timeout=0.5
                )
            else:
                call = generated_stub.ReadBlackboard(
                    contextunit_pb2.ContextUnit(), metadata=metadata_for(scenario), timeout=0.5
                )
            assert is_awaitable_contextunit_call(call)
            response = await call
            assert response.SerializeToString() == b""
            return

        with pytest.raises(grpc.aio.AioRpcError) as error:
            call = generated_stub.ReadBlackboard(
                contextunit_pb2.ContextUnit(), metadata=metadata_for(scenario), timeout=0.5
            )
            assert is_awaitable_contextunit_call(call)
            await call

    assert error.value.code() is scenario.expected_status


@pytest.mark.asyncio
async def test_standard_health_and_reflection_bypass_authentication_through_grpc(
    brain_config: BrainConfig,
) -> None:
    async with intercepted_channel(brain_config) as channel:
        health_response = await health_stub(channel).Check(health_pb2.HealthCheckRequest(), timeout=0.5)
        assert health_response.status is health_pb2.HealthCheckResponse.SERVING

        reflect = channel.stream_stream(
            "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
            request_serializer=bytes,
            response_deserializer=bytes,
        )
        responses = reflect(iter((b"reflection-request",)), timeout=0.5)
        assert [response async for response in responses] == [b"reflection-request"]

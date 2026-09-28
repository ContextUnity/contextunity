"""Real gRPC contracts for Brain permission interception."""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Generator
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
from contextunity.brain.service.interceptors import (
    RPC_PERMISSION_MAP,
    BrainPermissionInterceptor,
)
from contextunity.core import ContextToken, brain_pb2, brain_pb2_grpc, contextunit_pb2
from contextunity.core.authz import get_auth_context
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.narrowing import object_attr
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound
from grpc_health.v1 import health, health_pb2, health_pb2_grpc

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_EXPECTED_DESCRIPTOR_PERMISSIONS: dict[str, str] = {
    "SearchCells": Permissions.BRAIN_READ,
    "CreateCellEdges": Permissions.BRAIN_WRITE,
    "ReviseCellEdges": Permissions.BRAIN_WRITE,
    "TraverseCellGraph": Permissions.BRAIN_READ,
    "IngestDocument": Permissions.BRAIN_WRITE,
    "UpsertCell": Permissions.BRAIN_WRITE,
    "QueryCells": Permissions.BRAIN_READ,
    "RetrieveContext": Permissions.BRAIN_READ,
    "GetCell": Permissions.BRAIN_READ,
    "DeleteDocument": Permissions.BRAIN_WRITE,
    "ProposeEngram": Permissions.BRAIN_WRITE,
    "CurateEngram": Permissions.BRAIN_WRITE,
    "GetEngram": Permissions.BRAIN_READ,
    "ResolveEngramsByEvidenceRefs": Permissions.BRAIN_READ,
    "GrantEngramSource": Permissions.BRAIN_WRITE,
    "RevokeEngramSourceGrant": Permissions.BRAIN_WRITE,
    "SetTenantEngramAuthority": Permissions.BRAIN_WRITE,
    "SelectEngramSources": "brain:engram:consolidate",
    "CheckEngramSourceEligibility": "brain:engram:consolidate",
    "RecordEngramOperationAttempt": "brain:engram:consolidate",
    "GetEngramOperationReceipt": "brain:engram:consolidate",
    "FinalizeEngramConsolidation": "brain:engram:consolidate",
    "GetEngramView": Permissions.BRAIN_READ,
    "FocusEngramView": Permissions.BRAIN_READ,
    "ExpandEngramView": Permissions.BRAIN_READ,
    "GetEngramViewCells": Permissions.BRAIN_READ,
    "QueryEngrams": Permissions.BRAIN_READ,
    "EnqueueCellEmbedding": Permissions.BRAIN_WRITE,
    "ClaimCellEmbeddingJobs": Permissions.BRAIN_EMBED,
    "EmbedClaimedCell": Permissions.BRAIN_EMBED,
    "FailCellEmbeddingJob": Permissions.BRAIN_EMBED,
    "GetCellEmbeddingStatus": Permissions.BRAIN_READ,
    "GetEmbeddingCapability": Permissions.BRAIN_READ,
    "AppendConversationRecord": Permissions.MEMORY_WRITE,
    "QueryConversationHistory": Permissions.CONVERSATION_READ,
    "GetConversationHistoryStats": Permissions.CONVERSATION_READ,
    "ApplyConversationRetention": Permissions.MEMORY_WRITE,
    "ApplyExecutionTraceRetention": Permissions.TRACE_WRITE,
    "WriteBlackboard": Permissions.MEMORY_WRITE,
    "ReadBlackboard": Permissions.MEMORY_READ,
    "PruneExpiredBlackboard": Permissions.MEMORY_WRITE,
    "RecordSynapse": Permissions.MEMORY_WRITE,
    "QuerySynapses": Permissions.MEMORY_READ,
    "UpdateSynapseQ": Permissions.MEMORY_WRITE,
    "ReportOutcomeObservation": Permissions.ADMIN_WRITE,
    "LogTrace": Permissions.TRACE_WRITE,
    "GetTraces": Permissions.TRACE_READ,
    "ReserveExecutionTraceArtifact": Permissions.TRACE_WRITE,
    "FinalizeExecutionTraceArtifact": Permissions.TRACE_WRITE,
    "GetExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_READ,
    "ArchiveExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_LIFECYCLE,
    "RestoreExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_LIFECYCLE,
    "PurgeExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_LIFECYCLE,
    "ReportFaultOccurrence": Permissions.TRACE_WRITE,
    "ReportMitigationAttempt": Permissions.TRACE_WRITE,
    "ReportRecoveryEvidence": Permissions.TRACE_WRITE,
    "ResolveDebugCase": Permissions.TRACE_WRITE,
    "ReopenDebugCase": Permissions.TRACE_WRITE,
    "GetDebugCase": Permissions.TRACE_READ,
    "QueryDebugCases": Permissions.TRACE_READ,
    "QueryRecurringFaults": Permissions.TRACE_READ,
    "MatchDuckDB": Permissions.BRAIN_READ,
    "ListTenants": Permissions.ADMIN_READ,
    "AdminSearchTraces": Permissions.ADMIN_READ,
    "AdminGetTraceDetails": Permissions.ADMIN_READ,
    "AdminGetSystemAnalytics": Permissions.ADMIN_READ,
    "AdminGetMemoryLayerStats": Permissions.ADMIN_READ,
    "AdminGetFilterOptions": Permissions.ADMIN_READ,
    "AdminGetSessionTraces": Permissions.ADMIN_READ,
    "AdminGetCells": Permissions.ADMIN_READ,
    "AdminGetAnalyticsSummary": Permissions.ADMIN_READ,
}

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


@asynccontextmanager
async def brain_stub(
    config: BrainConfig,
    tenant_to_assert: str | None = None,
) -> AsyncGenerator[
    tuple[brain_pb2_grpc.BrainServiceStub, str],
    None,
]:
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])

    async def list_tenants(
        request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        from contextunity.brain.service.helpers import (
            validate_tenant_access,
            validate_token_for_read,
        )

        validate_token_for_read(
            request,
            None,
            context,
            required_permission=Permissions.ADMIN_READ,
        )
        auth_context = get_auth_context()
        assert auth_context is not None
        if tenant_to_assert is not None:
            validate_tenant_access(auth_context.token, tenant_to_assert, context)
        return contextunit_pb2.ContextUnit()

    handlers = grpc.method_handlers_generic_handler(
        "contextunity.brain.BrainService",
        {
            "ReadBlackboard": grpc.unary_unary_rpc_method_handler(
                read_blackboard,
                request_deserializer=contextunit_pb2.ContextUnit.FromString,
                response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
            ),
            "ListTenants": grpc.unary_unary_rpc_method_handler(
                list_tenants,
                request_deserializer=contextunit_pb2.ContextUnit.FromString,
                response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
            ),
        },
    )
    server.add_generic_rpc_handlers((handlers,))
    health_servicer = health.HealthServicer()
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    health_registrar = object_attr(health_pb2_grpc, "add_HealthServicer_to_server")
    if not isinstance(health_registrar, _HealthRegistrar):
        raise TypeError("official gRPC health registrar has an invalid contract")
    health_registrar(health_servicer, server)
    reflection = grpc.method_handlers_generic_handler(
        "grpc.reflection.v1.ServerReflection",
        {
            "ServerReflectionInfo": grpc.stream_stream_rpc_method_handler(
                reflect_standard_request,
                request_deserializer=bytes,
                response_serializer=bytes,
            )
        },
    )
    server.add_generic_rpc_handlers((reflection,))
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    generated_stub = brain_pb2_grpc.BrainServiceStub(channel)
    try:
        yield (generated_stub, f"127.0.0.1:{port}")
    finally:
        await channel.close()
        await server.stop(0)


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


def test_rpc_permission_map_equals_full_generated_descriptor_surface() -> None:
    methods = brain_pb2.DESCRIPTOR.services_by_name["BrainService"].methods
    descriptor_names = {method.name for method in methods}

    assert set(_EXPECTED_DESCRIPTOR_PERMISSIONS) == descriptor_names
    assert RPC_PERMISSION_MAP == _EXPECTED_DESCRIPTOR_PERMISSIONS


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
    async with brain_stub(brain_config, scenario.tenant_to_assert) as (generated_stub, _address):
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
    async with brain_stub(brain_config) as (_generated_stub, address):
        channel = grpc.aio.insecure_channel(address)
        try:
            health_response = await health_stub(channel).Check(health_pb2.HealthCheckRequest(), timeout=0.5)
            assert health_response.status is health_pb2.HealthCheckResponse.SERVING

            reflect = channel.stream_stream(
                "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
                request_serializer=bytes,
                response_deserializer=bytes,
            )
            responses = reflect(iter((b"reflection-request",)), timeout=0.5)
            assert [response async for response in responses] == [b"reflection-request"]
        finally:
            await channel.close()

"""In-process Shield trace-artifact transport contracts."""

from __future__ import annotations

from base64 import b64encode
from uuid import uuid4

import grpc
import pytest
from contextunity.core import ShieldClient, contextunit_pb2, shield_pb2_grpc
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk import ContextUnit as SdkContextUnit
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.core.signing import HmacBackend

from tests.integration_inproc.loopback import open_channel
from tests.integration_inproc.shield.session_support import mint_session
from tests.integration_inproc.shield.tenant_transport_context import BearerToken

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _trace_request() -> ProtectExecutionTraceArtifactRequest:
    return ProtectExecutionTraceArtifactRequest(
        purpose="execution_trace_artifact/model_io",
        identity=ExecutionTraceArtifactIdentity(
            tenant_id="test-project",
            project_id="test-project",
            user_id="user-a",
            trace_id=uuid4(),
            graph_run_id=uuid4(),
            invocation_id=uuid4(),
            provider_attempt_id=uuid4(),
            artifact_kind="model_io",
        ),
        artifact_id=uuid4(),
        plaintext_b64=b64encode(b'{"request":"transport secret"}').decode(),
    )


def _wire(
    model: ProtectExecutionTraceArtifactRequest | UnprotectExecutionTraceArtifactRequest,
) -> contextunit_pb2.ContextUnit:
    return SdkContextUnit(payload=model.model_dump(mode="json")).to_protobuf(contextunit_pb2)


async def _mint_trace_session(
    shield_grpc_addr: str,
    *,
    permissions: tuple[str, ...] = (Permissions.SHIELD_TRACE_ARTIFACT_PROTECT,),
) -> str:
    return await mint_session(shield_grpc_addr, permissions=permissions)


@pytest.mark.asyncio
async def test_encrypt_decrypt_round_trip_over_inproc_grpc(shield_grpc_addr: str) -> None:
    """Public Encrypt/Decrypt require trace-artifact permission at the interceptor."""
    request = _trace_request()
    bearer = await _mint_trace_session(shield_grpc_addr)

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        envelope = await client.protect_execution_trace_artifact(request)
        plaintext = await client.unprotect_execution_trace_artifact(
            UnprotectExecutionTraceArtifactRequest(envelope=envelope)
        )

    assert plaintext.plaintext_b64 == request.plaintext_b64

    denied_bearer = await _mint_trace_session(
        shield_grpc_addr,
        permissions=(Permissions.BRAIN_READ,),
    )
    denied_metadata = (("authorization", f"Bearer {denied_bearer}"),)
    async with open_channel(shield_grpc_addr) as channel:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        with pytest.raises(grpc.aio.AioRpcError) as encrypt_exc:
            await stub.Encrypt(_wire(request), metadata=denied_metadata)
        with pytest.raises(grpc.aio.AioRpcError) as decrypt_exc:
            await stub.Decrypt(
                _wire(UnprotectExecutionTraceArtifactRequest(envelope=envelope)),
                metadata=denied_metadata,
            )

    encrypt_details = encrypt_exc.value.details() or ""
    decrypt_details = decrypt_exc.value.details() or ""
    assert encrypt_exc.value.code() == grpc.StatusCode.PERMISSION_DENIED
    assert request.plaintext_b64 not in str(encrypt_exc.value)
    assert request.plaintext_b64 not in encrypt_details
    assert decrypt_exc.value.code() == grpc.StatusCode.PERMISSION_DENIED
    assert request.plaintext_b64 not in str(decrypt_exc.value)
    assert request.plaintext_b64 not in decrypt_details
    assert envelope.ciphertext_b64 not in str(decrypt_exc.value)
    assert envelope.ciphertext_b64 not in decrypt_details


@pytest.mark.asyncio
async def test_encrypt_fails_closed_without_trace_artifact_protector(
    shield_grpc_addr: str,
    shield_grpc_addr_without_master_key: str,
) -> None:
    """A real Shield server without a master key rejects Encrypt before release."""
    bearer = await _mint_trace_session(shield_grpc_addr)

    async with ShieldClient(
        host=shield_grpc_addr_without_master_key,
        token=BearerToken(bearer),
    ) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.protect_execution_trace_artifact(_trace_request())

    assert "FAILED_PRECONDITION" in str(exc.value)


@pytest.mark.asyncio
async def test_issue_session_token_fails_closed_with_wrong_master_key(
    shield_grpc_addr_with_wrong_master_key: str,
) -> None:
    """A real PKI server exposes encrypted-key mismatch as FAILED_PRECONDITION."""
    request = SdkContextUnit(payload={"project_id": "test-project"}).to_protobuf(contextunit_pb2)
    async with open_channel(shield_grpc_addr_with_wrong_master_key) as channel:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        with pytest.raises(grpc.aio.AioRpcError) as exc:
            await stub.IssueSessionToken(
                request,
                metadata=HmacBackend("test-project", "test-secret-1234").get_auth_metadata(),
            )

    assert exc.value.code() == grpc.StatusCode.FAILED_PRECONDITION


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "outside_value"),
    [
        pytest.param("tenant_id", "other-tenant", id="cross-tenant"),
        pytest.param("project_id", "other-project", id="cross-project"),
    ],
)
async def test_decrypt_denial_never_reveals_plaintext(
    shield_grpc_addr: str,
    field: str,
    outside_value: str,
) -> None:
    """Cross-tenant and cross-project envelope claims fail before plaintext release."""
    request = _trace_request()
    bearer = await _mint_trace_session(shield_grpc_addr)

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        envelope = await client.protect_execution_trace_artifact(request)
        denied_envelope = envelope.model_copy(
            update={"identity": envelope.identity.model_copy(update={field: outside_value})}
        )
        with pytest.raises(PlatformServiceError) as exc:
            await client.unprotect_execution_trace_artifact(
                UnprotectExecutionTraceArtifactRequest(envelope=denied_envelope)
            )

    assert "PERMISSION_DENIED" in str(exc.value)
    assert request.plaintext_b64 not in str(exc.value)
    assert request.plaintext_b64 not in str(exc.value.details)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "outside_value"),
    [
        pytest.param("tenant_id", "other-tenant", id="cross-tenant"),
        pytest.param("project_id", "other-project", id="cross-project"),
    ],
)
async def test_encrypt_denial_rejects_cross_tenant_or_project_binding(
    shield_grpc_addr: str,
    field: str,
    outside_value: str,
) -> None:
    """Public Encrypt rejects artifact identities outside the signed token binding."""
    request = _trace_request()
    bearer = await _mint_trace_session(shield_grpc_addr)
    denied_request = request.model_copy(update={"identity": request.identity.model_copy(update={field: outside_value})})

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.protect_execution_trace_artifact(denied_request)

    assert "PERMISSION_DENIED" in str(exc.value)

"""In-process Shield trace-artifact transport contracts."""

from __future__ import annotations

import asyncio
from base64 import b64encode
from uuid import uuid4

import grpc
import pytest
from contextunity.core import ShieldClient, TokenBuilder, contextunit_pb2, shield_pb2_grpc
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk import ContextUnit as SdkContextUnit
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.core.sdk.types import TokenProviderFactory
from contextunity.core.signing import HmacBackend
from contextunity.core.signing.shield_client import request_session_token

<<<<<<< HEAD
pytestmark = [pytest.mark.integration, pytest.mark.inproc]
=======
pytestmark = pytest.mark.inproc
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)


class _SessionBearer:
    """Token provider that presents one Shield-issued session bearer."""

    def __init__(self, bearer: str) -> None:
        self._bearer = bearer

    def __call__(self) -> str:
        return self._bearer


def _session_token(bearer: str) -> TokenProviderFactory:
    return _SessionBearer(bearer)


def _trace_request() -> ProtectExecutionTraceArtifactRequest:
    return ProtectExecutionTraceArtifactRequest(
        purpose="execution_trace_artifact/model_io",
        identity=ExecutionTraceArtifactIdentity(
            tenant_id="test-project",
            project_id="test-project",
<<<<<<< HEAD
            user_id="user-a",
=======
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
            trace_id=uuid4(),
            graph_run_id=uuid4(),
            invocation_id=uuid4(),
            provider_attempt_id=uuid4(),
            artifact_kind="model_io",
        ),
        artifact_id=uuid4(),
        plaintext_b64=b64encode(b'{"request":"transport secret"}').decode(),
    )


async def _mint_trace_session(
    shield_grpc_addr: str,
    *,
    permissions: tuple[str, ...] = (Permissions.SHIELD_TRACE_ARTIFACT_PROTECT,),
) -> str:
    requested = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=3600.0,
    )
    bearer, _kid, _expires_at = await asyncio.to_thread(
        request_session_token,
        "test-project",
        shield_grpc_addr,
        HmacBackend("test-project", "test-secret-1234"),
        None,
        requested,
    )
    return bearer


@pytest.mark.asyncio
async def test_encrypt_decrypt_round_trip_over_inproc_grpc(shield_grpc_addr: str) -> None:
    """Public Encrypt/Decrypt require trace-artifact permission at the interceptor."""
    request = _trace_request()
    bearer = await _mint_trace_session(shield_grpc_addr)

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        envelope = await client.protect_execution_trace_artifact(request)
        plaintext = await client.unprotect_execution_trace_artifact(
            UnprotectExecutionTraceArtifactRequest(envelope=envelope)
        )

    assert plaintext.plaintext_b64 == request.plaintext_b64

    denied_bearer = await _mint_trace_session(
        shield_grpc_addr,
        permissions=(Permissions.BRAIN_READ,),
    )
    channel = grpc.aio.insecure_channel(shield_grpc_addr)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        with pytest.raises(grpc.aio.AioRpcError) as encrypt_exc:
            await stub.Encrypt(
                SdkContextUnit(payload=request.model_dump(mode="json")).to_protobuf(contextunit_pb2),
                metadata=(("authorization", f"Bearer {denied_bearer}"),),
            )
        with pytest.raises(grpc.aio.AioRpcError) as decrypt_exc:
            await stub.Decrypt(
                SdkContextUnit(
                    payload=UnprotectExecutionTraceArtifactRequest(envelope=envelope).model_dump(mode="json")
                ).to_protobuf(contextunit_pb2),
                metadata=(("authorization", f"Bearer {denied_bearer}"),),
            )
    finally:
        await channel.close()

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
        token=_session_token(bearer),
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
    channel = grpc.aio.insecure_channel(shield_grpc_addr_with_wrong_master_key)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        with pytest.raises(grpc.aio.AioRpcError) as exc:
            await stub.IssueSessionToken(
                request,
                metadata=HmacBackend("test-project", "test-secret-1234").get_auth_metadata(),
            )
    finally:
        await channel.close()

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

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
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

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.protect_execution_trace_artifact(denied_request)

    assert "PERMISSION_DENIED" in str(exc.value)

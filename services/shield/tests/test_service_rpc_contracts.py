from __future__ import annotations

from base64 import b64encode
from unittest.mock import MagicMock
from uuid import uuid4

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.sdk import ContextUnit
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectedExecutionTraceArtifactEnvelope,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import GrpcServicerContext
from contextunity.shield.helpers import struct_to_payload
from contextunity.shield.service.shield_service import ShieldService
from contextunity.shield.trace_artifact_protector import TraceArtifactProtector
from cryptography.fernet import Fernet


class _GrpcTestContext:
    """Minimal gRPC context for ``@grpc_error_handler`` tests."""

    def __init__(self) -> None:
        self.code: object | None = None
        self.details: str | None = None
        self.trailing: tuple[tuple[str, str], ...] = ()

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        self.trailing = metadata

    async def abort(self, code: object, details: str) -> None:
        self.code = code
        self.details = details
        raise grpc.RpcError("abort")

    def set_code(self, code: object) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        self.details = details

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


assert isinstance(_GrpcTestContext(), GrpcServicerContext)


def _protection_request() -> ProtectExecutionTraceArtifactRequest:
    return ProtectExecutionTraceArtifactRequest(
        purpose="execution_trace_artifact/model_io",
        identity=ExecutionTraceArtifactIdentity(
            tenant_id="tenant-a",
            project_id="project-a",
            trace_id=uuid4(),
            graph_run_id=uuid4(),
            invocation_id=uuid4(),
            provider_attempt_id=uuid4(),
            artifact_kind="model_io",
        ),
        artifact_id=uuid4(),
        plaintext_b64=b64encode(b'{"request":"hello"}').decode(),
    )


@pytest.mark.asyncio
async def test_encrypt_decrypt_rpc_is_purpose_and_project_bound(monkeypatch):
    import contextunity.shield.service.shield_service as service_module

    service = ShieldService.__new__(ShieldService)
    service._trace_artifact_protector = TraceArtifactProtector(Fernet.generate_key().decode())
    context = _GrpcTestContext()
    request = _protection_request()
    token = MagicMock(project_binding=ProjectBound("project-a"))
    monkeypatch.setattr(service_module, "get_auth_context", lambda: MagicMock(token=token))

    async def _tenant(_context, payload_tenant_id=None):
        return payload_tenant_id

    monkeypatch.setattr(service_module, "_resolve_tenant_id", _tenant)
    encrypted = await service.Encrypt(
        ContextUnit(payload=request.model_dump(mode="json")).to_protobuf(contextunit_pb2), context
    )
    envelope = ProtectedExecutionTraceArtifactEnvelope.model_validate(struct_to_payload(encrypted.payload))
    decrypted = await service.Decrypt(
        ContextUnit(
            payload=UnprotectExecutionTraceArtifactRequest(envelope=envelope).model_dump(mode="json")
        ).to_protobuf(contextunit_pb2),
        context,
    )

    assert struct_to_payload(decrypted.payload)["plaintext_b64"] == request.plaintext_b64


@pytest.mark.asyncio
async def test_encrypt_rpc_rejects_cross_project_binding(monkeypatch):
    import contextunity.shield.service.shield_service as service_module

    service = ShieldService.__new__(ShieldService)
    service._trace_artifact_protector = TraceArtifactProtector(Fernet.generate_key().decode())
    context = _GrpcTestContext()
    monkeypatch.setattr(
        service_module,
        "get_auth_context",
        lambda: MagicMock(token=MagicMock(project_binding=ProjectBound("project-b"))),
    )

    async def _tenant(_context, payload_tenant_id=None):
        return payload_tenant_id

    monkeypatch.setattr(service_module, "_resolve_tenant_id", _tenant)
    with pytest.raises(grpc.RpcError):
        await service.Encrypt(
            ContextUnit(payload=_protection_request().model_dump(mode="json")).to_protobuf(contextunit_pb2),
            context,
        )

    assert context.code == grpc.StatusCode.PERMISSION_DENIED
    assert context.details == "Trace artifact protection binding denied."


@pytest.mark.asyncio
async def test_encrypt_rpc_fails_closed_when_protector_unavailable():
    service = ShieldService.__new__(ShieldService)
    service._trace_artifact_protector = None
    context = _GrpcTestContext()

    with pytest.raises(grpc.RpcError):
        await service.Encrypt(
            ContextUnit(payload=_protection_request().model_dump(mode="json")).to_protobuf(contextunit_pb2),
            context,
        )

    assert context.code == grpc.StatusCode.FAILED_PRECONDITION
    assert context.details == "Trace artifact protector is unavailable."


@pytest.mark.asyncio
async def test_shield_decryption_error_aborts_failed_precondition():
    from contextunity.core.exceptions import ShieldDecryptionError

    service = ShieldService.__new__(ShieldService)
    service._pki = MagicMock()
    service._pki.issue_session_token.side_effect = ShieldDecryptionError("decryption failed")

    context = _GrpcTestContext()

    with pytest.raises(grpc.RpcError):
        await service.IssueSessionToken(object(), context)

    assert context.code == grpc.StatusCode.FAILED_PRECONDITION
    assert context.details is not None
    assert "decryption failed" in context.details

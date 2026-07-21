from __future__ import annotations

from base64 import b64encode
from uuid import uuid4

import pytest
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.trace_artifact_protector import TraceArtifactProtector
from cryptography.fernet import Fernet


def _request() -> ProtectExecutionTraceArtifactRequest:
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
        plaintext_b64=b64encode(b'{"request":"hello","response":"world"}').decode(),
    )


def test_protector_round_trip_binds_identity_and_is_deterministically_digested() -> None:
    protector = TraceArtifactProtector(Fernet.generate_key().decode())
    request = _request()

    first = protector.protect(request)
    second = protector.protect(request)
    recovered = protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=first))

    assert first.ciphertext_b64 != second.ciphertext_b64
    assert first.content_digest == second.content_digest
    assert recovered.plaintext_b64 == request.plaintext_b64
    assert recovered.identity == request.identity


def test_protector_rejects_cross_attempt_binding_and_tamper() -> None:
    protector = TraceArtifactProtector(Fernet.generate_key().decode())
    envelope = protector.protect(_request())
    wrong_identity = envelope.identity.model_copy(update={"provider_attempt_id": uuid4()})

    rebound = envelope.model_copy(update={"identity": wrong_identity})
    with pytest.raises(ShieldValidationError, match="binding mismatch"):
        protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=rebound))

    tampered = envelope.model_copy(update={"ciphertext_b64": envelope.ciphertext_b64[:-2] + "AA"})
    with pytest.raises(ShieldValidationError, match="ciphertext is invalid"):
        protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=tampered))


def test_protector_is_unavailable_without_shield_key() -> None:
    with pytest.raises(ShieldValidationError, match="unavailable"):
        TraceArtifactProtector("")

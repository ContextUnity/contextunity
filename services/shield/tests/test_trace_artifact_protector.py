from __future__ import annotations

from base64 import b64encode
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.trace_artifact_protector import TraceArtifactProtector
from cryptography.fernet import Fernet

type TamperMutation = tuple[Literal["identity", "envelope"], str, str | UUID, str]


TAMPER_MUTATIONS: tuple[TamperMutation, ...] = (
    ("identity", "tenant_id", "tenant-b", "binding mismatch"),
    ("identity", "project_id", "project-b", "binding mismatch"),
    ("identity", "trace_id", uuid4(), "binding mismatch"),
    ("identity", "graph_run_id", uuid4(), "binding mismatch"),
    ("identity", "invocation_id", uuid4(), "binding mismatch"),
    ("identity", "provider_attempt_id", uuid4(), "binding mismatch"),
    ("identity", "artifact_kind", "tampered", "binding mismatch"),
    ("envelope", "purpose", "execution_trace_artifact/tampered", "binding mismatch"),
    ("envelope", "artifact_id", uuid4(), "binding mismatch"),
    ("envelope", "ciphertext_b64", "", "ciphertext is invalid"),
    ("envelope", "content_digest", "", "content digest mismatch"),
    ("envelope", "key_epoch", "tampered", "key epoch mismatch"),
)


@pytest.fixture
def protect_request() -> ProtectExecutionTraceArtifactRequest:
    return ProtectExecutionTraceArtifactRequest(
        purpose="execution_trace_artifact/model_io",
        identity=ExecutionTraceArtifactIdentity(
            tenant_id="tenant-a",
            project_id="project-a",
            user_id="user-a",
            trace_id=uuid4(),
            graph_run_id=uuid4(),
            invocation_id=uuid4(),
            provider_attempt_id=uuid4(),
            artifact_kind="model_io",
        ),
        artifact_id=uuid4(),
        plaintext_b64=b64encode(b'{"request":"hello","response":"world"}').decode(),
    )


def test_protector_round_trip_binds_identity_and_is_deterministically_digested(
    protect_request: ProtectExecutionTraceArtifactRequest,
) -> None:
    protector = TraceArtifactProtector(Fernet.generate_key().decode())

    first = protector.protect(protect_request)
    second = protector.protect(protect_request)
    recovered = protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=first))

    assert first.ciphertext_b64 != second.ciphertext_b64
    assert first.content_digest == second.content_digest
    assert first.key_epoch == "shield-master-v1"
    assert first.purpose == protect_request.purpose
    assert first.artifact_id == protect_request.artifact_id
    assert first.identity.tenant_id == protect_request.identity.tenant_id
    assert first.identity.project_id == protect_request.identity.project_id
    assert first.identity.trace_id == protect_request.identity.trace_id
    assert first.identity.graph_run_id == protect_request.identity.graph_run_id
    assert first.identity.invocation_id == protect_request.identity.invocation_id
    assert first.identity.provider_attempt_id == protect_request.identity.provider_attempt_id
    assert first.identity.artifact_kind == protect_request.identity.artifact_kind
    assert recovered.purpose == protect_request.purpose
    assert recovered.artifact_id == protect_request.artifact_id
    assert recovered.plaintext_b64 == protect_request.plaintext_b64
    assert recovered.content_digest == first.content_digest
    assert recovered.identity == protect_request.identity


@pytest.mark.parametrize(
    ("scope", "field", "replacement", "error"),
    TAMPER_MUTATIONS,
    ids=(
        "tenant",
        "project",
        "trace",
        "graph-run",
        "invocation",
        "provider-attempt",
        "artifact-kind",
        "purpose",
        "artifact-id",
        "ciphertext",
        "digest",
        "key-epoch",
    ),
)
def test_protector_rejects_tampered_binding_or_content(
    protect_request: ProtectExecutionTraceArtifactRequest,
    scope: Literal["identity", "envelope"],
    field: str,
    replacement: str | UUID,
    error: str,
) -> None:
    protector = TraceArtifactProtector(Fernet.generate_key().decode())
    envelope = protector.protect(protect_request)

    if scope == "identity":
        tampered_identity = envelope.identity.model_copy(update={field: replacement})
        tampered_envelope = envelope.model_copy(update={"identity": tampered_identity})
    else:
        tampered_envelope = envelope.model_copy(update={field: replacement})

    with pytest.raises(ShieldValidationError, match=error):
        protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=tampered_envelope))


def test_protector_is_unavailable_without_shield_key() -> None:
    with pytest.raises(ShieldValidationError, match="unavailable"):
        TraceArtifactProtector("")

from __future__ import annotations

import asyncio
import hashlib
import hmac
from base64 import b64encode
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.shield.admin import rotate_purpose_key_db
from contextunity.shield.config import load_config
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.key_derivation import KeyPurpose, derive_purpose_digest_key, derive_purpose_fernet
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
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
    assert first.key_epoch == "shield-trace-artifact-v1"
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


@pytest.mark.parametrize("key_version", [1, 2])
def test_protector_uses_separate_purpose_keys_for_cipher_and_digest(
    protect_request: ProtectExecutionTraceArtifactRequest, key_version: int
) -> None:
    master_key = Fernet.generate_key().decode()
    purpose = KeyPurpose.TRACE_ARTIFACT

    envelope = TraceArtifactProtector(master_key, key_version).protect(protect_request)

    canonical = derive_purpose_fernet(master_key, purpose, key_version=key_version).decrypt(envelope.ciphertext_b64)
    digest_key = derive_purpose_digest_key(master_key, purpose, key_version=key_version)
    digest = hmac.new(digest_key.encode(), b64encode(canonical), hashlib.sha256).hexdigest()
    assert envelope.content_digest == f"hmac-sha256:{digest}"
    assert envelope.key_epoch == f"shield-trace-artifact-v{key_version}"

    reader = TraceArtifactProtector(master_key, key_version)
    recovered = reader.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=envelope))
    assert recovered.plaintext_b64 == protect_request.plaintext_b64
    assert recovered.identity == protect_request.identity
    other_epoch = envelope.model_copy(update={"key_epoch": f"shield-trace-artifact-v{3 - key_version}"})
    with pytest.raises(ShieldValidationError, match="key epoch mismatch"):
        reader.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=other_epoch))


@pytest.mark.parametrize("source", ["legacy-master-key", "other-purpose", "other-version"])
def test_protector_rejects_ciphertext_of_another_key(
    protect_request: ProtectExecutionTraceArtifactRequest, source: str
) -> None:
    master_key = Fernet.generate_key().decode()
    protector = TraceArtifactProtector(master_key)
    envelope = protector.protect(protect_request)
    canonical = derive_purpose_fernet(master_key, KeyPurpose.TRACE_ARTIFACT).decrypt(envelope.ciphertext_b64)
    other = {
        "legacy-master-key": Fernet(master_key),
        "other-purpose": derive_purpose_fernet(master_key, KeyPurpose.SECRET_STORE),
        "other-version": derive_purpose_fernet(master_key, KeyPurpose.TRACE_ARTIFACT, key_version=2),
    }[source]
    # Digest and epoch stay valid, so only the cipher key can reject the envelope.
    foreign = envelope.model_copy(update={"ciphertext_b64": other.encrypt(canonical).decode()})

    with pytest.raises(ShieldValidationError, match="ciphertext is invalid"):
        protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=foreign))


def test_artifact_stays_readable_after_secret_store_key_rotation(
    protect_request: ProtectExecutionTraceArtifactRequest, monkeypatch: pytest.MonkeyPatch, local_shield_db: Path
) -> None:
    config = load_config()
    store = SqliteSecretStore(str(local_shield_db), master_key=config.shield_master_key)
    asyncio.run(store.put("api/key", "secret-value"))
    envelope = TraceArtifactProtector(config.shield_master_key, config.key_version(KeyPurpose.TRACE_ARTIFACT)).protect(
        protect_request
    )

    rotate_purpose_key_db(KeyPurpose.SECRET_STORE, to_version=2)
    monkeypatch.setenv("SHIELD_SECRET_STORE_KEY_VERSION", "2")

    config = load_config()
    protector = TraceArtifactProtector(config.shield_master_key, config.key_version(KeyPurpose.TRACE_ARTIFACT))
    recovered = protector.unprotect(UnprotectExecutionTraceArtifactRequest(envelope=envelope))
    assert recovered.plaintext_b64 == protect_request.plaintext_b64
    rotated = SqliteSecretStore(
        str(local_shield_db),
        master_key=config.shield_master_key,
        key_version=config.key_version(KeyPurpose.SECRET_STORE),
    )
    secret = asyncio.run(rotated.get("api/key"))
    assert secret is not None and secret.value == "secret-value"


def test_protector_is_unavailable_without_shield_key() -> None:
    with pytest.raises(ShieldValidationError, match="unavailable"):
        TraceArtifactProtector("")

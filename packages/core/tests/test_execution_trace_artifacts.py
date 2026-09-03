"""Closed Execution Trace artifacts: ordered model I/O, error redaction, location-free refs."""

from __future__ import annotations

from base64 import b64encode
from typing import Literal
from uuid import uuid4

import pytest
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ExecutionTraceArtifactFinalizationReceipt,
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactLifecycleProfile,
    ExecutionTraceArtifactRef,
    ExecutionTraceArtifactReservationReceipt,
    ModelIOChannel,
    ModelIOContent,
    ModelIOContentKind,
    ModelIOContentPart,
    ModelIOMimeType,
    ProtectedExecutionTraceArtifactEnvelope,
    ProtectedModelIOSettings,
    ProtectExecutionTraceArtifactRequest,
    UnprotectedExecutionTraceArtifact,
    UnprotectExecutionTraceArtifactRequest,
)
from pydantic import ValidationError

pytestmark = pytest.mark.unit

_KEYED_DIGEST = "hmac-sha256:" + ("ab" * 32)
_LOCATION_KEYS = ("ciphertext", "object_uri", "content")


def _identity() -> ExecutionTraceArtifactIdentity:
    return ExecutionTraceArtifactIdentity(
        tenant_id="tenant-a",
        project_id="project-a",
        user_id="user-a",
        trace_id=uuid4(),
        graph_run_id=uuid4(),
        invocation_id=uuid4(),
        provider_attempt_id=uuid4(),
        artifact_kind="model_io",
    )


def _part(
    *,
    sequence: int,
    channel: ModelIOChannel,
    content: str,
    content_kind: ModelIOContentKind = "text",
    mime_type: ModelIOMimeType = "text/plain",
) -> ModelIOContentPart:
    encoded = content.encode("utf-8")
    return ModelIOContentPart(
        sequence=sequence,
        channel=channel,
        content_kind=content_kind,
        mime_type=mime_type,
        content=content,
        byte_count=len(encoded),
    )


def _assert_location_free(payload: dict[str, object]) -> None:
    for key in _LOCATION_KEYS:
        assert key not in payload


def test_model_io_content_is_closed_ordered_and_bounded() -> None:
    request = _part(sequence=0, channel="system", content="be concise")
    response = _part(sequence=0, channel="assistant", content="done")

    content = ModelIOContent(
        request_parts=[request],
        response_parts=[response],
        provider_status="succeeded",
    )
    payload = content.model_dump(mode="json")

    assert content.content_schema == "contextunity.model-io-content/v1"
    assert payload["request_parts"][0]["sequence"] == 0
    _assert_location_free(payload)

    with pytest.raises(ValidationError, match="visible response"):
        ModelIOContent(
            request_parts=[request],
            response_parts=[],
            provider_status="succeeded",
        )
    with pytest.raises(ValidationError, match="contiguous"):
        ModelIOContent(
            request_parts=[_part(sequence=1, channel="user", content="hello")],
            response_parts=[],
            provider_status="failed",
        )
    with pytest.raises(ValidationError):
        ModelIOContent.model_validate({**payload, "object_uri": "s3://forbidden"})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("channel", "reasoning"),
        ("content_kind", "binary"),
        ("content_kind", "json"),
        ("mime_type", "application/octet-stream"),
    ],
)
def test_model_io_part_rejects_open_or_hidden_content_kinds(
    field: Literal["channel", "content_kind", "mime_type"],
    value: str,
) -> None:
    payload = _part(sequence=0, channel="user", content="hello").model_dump()
    payload[field] = value

    with pytest.raises(ValidationError):
        ModelIOContentPart.model_validate(payload)


def test_model_io_part_hides_raw_content_from_validation_error() -> None:
    sentinel = "secret-value-that-must-not-enter-errors"
    payload = _part(sequence=0, channel="user", content=sentinel).model_dump()
    payload["byte_count"] = 1

    with pytest.raises(ValidationError) as exc:
        ModelIOContentPart.model_validate(payload)

    assert sentinel not in str(exc.value)


def test_artifact_ref_carries_no_protected_content_or_location() -> None:
    ref = ExecutionTraceArtifactRef(
        artifact_id=uuid4(),
        identity=_identity(),
        capture_state="captured",
        storage_state="hot",
        content_digest=_KEYED_DIGEST,
        request_bytes=12,
        response_bytes=4,
    )
    payload = ref.model_dump(mode="json")
    _assert_location_free(payload)

    with pytest.raises(ValidationError):
        ExecutionTraceArtifactRef.model_validate({**payload, "object_uri": "s3://forbidden"})
    with pytest.raises(ValidationError, match="purged tombstone"):
        ExecutionTraceArtifactRef(
            artifact_id=uuid4(),
            identity=_identity(),
            capture_state="disabled",
            storage_state="hot",
            request_bytes=0,
            response_bytes=0,
        )
    with pytest.raises(ValidationError, match="keyed content digest"):
        ExecutionTraceArtifactRef(
            artifact_id=uuid4(),
            identity=_identity(),
            capture_state="captured",
            storage_state="hot",
            request_bytes=0,
            response_bytes=0,
        )
    with pytest.raises(ValidationError, match="cannot claim a content digest"):
        ExecutionTraceArtifactRef(
            artifact_id=uuid4(),
            identity=_identity(),
            capture_state="disabled",
            storage_state="purged",
            content_digest=_KEYED_DIGEST,
            request_bytes=0,
            response_bytes=0,
        )


def test_lifecycle_settings_and_protect_reject_unsafe_policy() -> None:
    profile = ExecutionTraceArtifactLifecycleProfile(
        profile_id="hot-default",
        hot_for_days=7,
        archive_after_days=30,
        purge_after_days=90,
        offload_profile_id="worker-cold",
    )
    settings = ProtectedModelIOSettings(
        protector="shield_rpc",
        lifecycle_profiles=(profile,),
    )
    assert settings.lifecycle_profile("hot-default").profile_id == "hot-default"
    with pytest.raises(ValueError, match="unknown artifact lifecycle profile"):
        settings.lifecycle_profile("missing")

    with pytest.raises(ValidationError, match="offload profile"):
        ExecutionTraceArtifactLifecycleProfile(
            profile_id="broken-archive",
            hot_for_days=7,
            archive_after_days=30,
        )
    with pytest.raises(ValidationError, match="hot retention"):
        ExecutionTraceArtifactLifecycleProfile(
            profile_id="archive-before-hot",
            hot_for_days=30,
            archive_after_days=7,
            offload_profile_id="worker-cold",
        )
    with pytest.raises(ValidationError, match="legal-hold"):
        ExecutionTraceArtifactLifecycleProfile(
            profile_id="hold",
            hot_for_days=7,
            purge_after_days=30,
            legal_hold=True,
        )
    with pytest.raises(ValidationError, match="unique"):
        ProtectedModelIOSettings(lifecycle_profiles=(profile, profile))
    with pytest.raises(ValidationError, match="lifecycle profiles"):
        ProtectedModelIOSettings(protector="shield_rpc")
    with pytest.raises(ValidationError, match="part ceiling"):
        ProtectedModelIOSettings(max_part_bytes=2_000, max_total_bytes=1_000)

    identity = _identity()
    artifact_id = uuid4()
    accepted = ProtectExecutionTraceArtifactRequest(
        purpose="execution_trace_artifact/model_io",
        identity=identity,
        artifact_id=artifact_id,
        plaintext_b64=b64encode(b"hello").decode("ascii"),
    )
    assert accepted.identity.tenant_id == "tenant-a"
    with pytest.raises(ValidationError, match="canonical base64"):
        ProtectExecutionTraceArtifactRequest(
            purpose="execution_trace_artifact/model_io",
            identity=identity,
            artifact_id=artifact_id,
            plaintext_b64="@@@@",
        )


def test_protected_envelopes_and_receipts_carry_no_location() -> None:
    identity = _identity()
    artifact_id = uuid4()
    envelope = ProtectedExecutionTraceArtifactEnvelope(
        purpose="execution_trace_artifact/model_io",
        identity=identity,
        artifact_id=artifact_id,
        ciphertext_b64=b64encode(b"opaque").decode("ascii"),
        content_digest=_KEYED_DIGEST,
        algorithm="fernet-v1",
        key_epoch="epoch-1",
    )
    artifact_ref = ExecutionTraceArtifactRef(
        artifact_id=artifact_id,
        identity=identity,
        capture_state="captured",
        storage_state="hot",
        content_digest=_KEYED_DIGEST,
        request_bytes=5,
        response_bytes=4,
    )
    closed_models = (
        envelope,
        UnprotectExecutionTraceArtifactRequest(envelope=envelope),
        UnprotectedExecutionTraceArtifact(
            purpose="execution_trace_artifact/model_io",
            identity=identity,
            artifact_id=artifact_id,
            plaintext_b64=b64encode(b"hello").decode("ascii"),
            content_digest=_KEYED_DIGEST,
        ),
        ExecutionTraceArtifactArchiveReceipt(
            artifact_id=artifact_id,
            identity=identity,
            content_digest=_KEYED_DIGEST,
            offload_profile_id="worker-cold",
            archive_generation=uuid4(),
            source_revision=2,
        ),
        ExecutionTraceArtifactReservationReceipt(
            artifact_id=artifact_id,
            content_digest=_KEYED_DIGEST,
            revision=1,
            outcome="created",
        ),
        ExecutionTraceArtifactFinalizationReceipt(
            artifact_id=artifact_id,
            content_digest=_KEYED_DIGEST,
            revision=2,
            outcome="finalized",
            artifact_ref=artifact_ref,
        ),
    )
    for model in closed_models:
        payload = model.model_dump(mode="json")
        assert "object_uri" not in payload
        with pytest.raises(ValidationError):
            type(model).model_validate({**payload, "object_uri": "s3://forbidden"})

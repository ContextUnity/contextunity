"""Protected-artifact lifecycle proof for owner-bound Engram evidence."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core.parsing import json_loads
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ExecutionTraceArtifactRef,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.core.types import is_object_dict

from contextunity.brain.core.exceptions import BrainValidationError


def validate_artifact_owner_row(
    row: Mapping[str, object], artifact: ExecutionTraceArtifactRef
) -> None:
    """Require one exact typed artifact ref and lifecycle-appropriate protected proof."""
    if row.get("content_schema") != "contextunity.model-io-content/v1":
        raise BrainValidationError("Engram artifact evidence has an unsupported content schema")
    expected = artifact.model_dump(mode="json")
    for field in ("capture_state", "storage_state", "request_bytes", "response_bytes"):
        if row.get(field) != expected[field]:
            raise BrainValidationError("Engram artifact reference is stale")
    if artifact.content_digest is not None and row.get("content_digest") != artifact.content_digest:
        raise BrainValidationError("Engram artifact reference is stale")
    envelope = _protected_envelope(row.get("protected_envelope"))
    raw_receipt = row.get("archive_receipt")
    identity = artifact.identity
    if artifact.capture_state != "captured" or artifact.storage_state == "purged":
        _require_tombstone(envelope, raw_receipt, identity.model_dump(mode="json"))
        return
    receipt = _archive_receipt(raw_receipt)
    _validate_artifact_proofs(envelope=envelope, receipt=receipt, artifact=artifact)
    if artifact.storage_state in {"hot", "archiving"}:
        if envelope is None or receipt is not None:
            raise BrainValidationError("Engram artifact evidence has invalid hot authority")
    elif artifact.storage_state == "cold":
        if envelope is not None or receipt is None:
            raise BrainValidationError("Engram artifact evidence has invalid cold authority")
    elif artifact.storage_state == "restoring":
        if receipt is None:
            raise BrainValidationError("Engram artifact evidence lacks restoring authority")
    elif artifact.storage_state == "purging":
        if (envelope is None) == (receipt is None):
            raise BrainValidationError("Engram artifact evidence has invalid purging authority")
    else:
        raise BrainValidationError("Engram artifact evidence has an unknown storage state")


def _validate_artifact_proofs(
    *,
    envelope: ProtectedExecutionTraceArtifactEnvelope | None,
    receipt: ExecutionTraceArtifactArchiveReceipt | None,
    artifact: ExecutionTraceArtifactRef,
) -> None:
    for proof in (envelope, receipt):
        if proof is not None and (
            proof.identity != artifact.identity
            or proof.artifact_id != artifact.artifact_id
            or proof.content_digest != artifact.content_digest
        ):
            raise BrainValidationError("Engram artifact evidence lacks exact protected identity")


def _require_tombstone(
    envelope: ProtectedExecutionTraceArtifactEnvelope | None,
    raw_receipt: object,
    identity: dict[str, object],
) -> None:
    if envelope is not None or _object(raw_receipt) != {"identity": identity}:
        raise BrainValidationError("Engram artifact evidence lacks exact purged identity")


def _protected_envelope(value: object) -> ProtectedExecutionTraceArtifactEnvelope | None:
    if value is None:
        return None
    try:
        return ProtectedExecutionTraceArtifactEnvelope.model_validate(_object(value))
    except ValueError as exc:
        raise BrainValidationError(
            "Engram artifact evidence has invalid protected identity"
        ) from exc


def _archive_receipt(value: object) -> ExecutionTraceArtifactArchiveReceipt | None:
    if value is None:
        return None
    try:
        return ExecutionTraceArtifactArchiveReceipt.model_validate(_object(value))
    except ValueError as exc:
        raise BrainValidationError(
            "Engram artifact evidence has invalid protected identity"
        ) from exc


def _object(value: object) -> dict[str, object]:
    if isinstance(value, str):
        try:
            value = json_loads(value)
        except ValueError as exc:
            raise BrainValidationError(
                "Engram owner evidence has invalid structured provenance"
            ) from exc
    if is_object_dict(value):
        return value
    raise BrainValidationError("Engram owner evidence has invalid structured provenance")

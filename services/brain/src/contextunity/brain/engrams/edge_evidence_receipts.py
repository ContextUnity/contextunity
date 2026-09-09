"""Receipt construction for current Cell dependencies behind Engram evidence."""

from __future__ import annotations

from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEvidenceRef,
    EngramProvenanceReceipt,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.provenance import provenance_from_dependencies


def dependency_receipt(
    *,
    cell_id: str,
    content_hash: str,
    source_id: str,
    source_revision_id: str,
    manifest_hash: str,
    scope_path: object,
    visibility: str,
    source_visibility: str,
    redaction_status: str,
    source_type: str,
    cell_owner: object,
    source_owner: object,
    user_id: str,
) -> EngramDependencyReceipt:
    """Validate one persisted Cell dependency receipt and enforce reader visibility."""
    if source_owner is not None and not isinstance(source_owner, str):
        raise BrainValidationError("Engram Cell dependency owner policy is invalid")
    expected_visibility = "private" if source_visibility == "user" else "tenant"
    if (
        source_visibility not in {"user", "tenant"}
        or cell_owner != source_owner
        or visibility != expected_visibility
    ):
        raise BrainValidationError("Engram Cell dependency owner policy is invalid")
    try:
        receipt = EngramDependencyReceipt.model_validate(
            {
                "cell_id": cell_id,
                "content_hash": content_hash,
                "source_id": source_id,
                "source_revision_id": source_revision_id,
                "manifest_hash": manifest_hash,
                "scope_path": scope_path,
                "visibility": visibility,
                "owner_user_id": source_owner,
                "source_visibility": source_visibility,
                "redaction_status": redaction_status,
                "source_type": source_type,
            }
        )
    except (TypeError, ValueError) as exc:
        raise BrainValidationError("Engram Cell dependency receipt is invalid") from exc
    if receipt.visibility == "private" and receipt.owner_user_id != user_id:
        raise BrainValidationError("Engram Cell dependency is not visible to this user")
    return receipt


def provenance_receipt(
    dependencies: tuple[EngramDependencyReceipt, ...], evidence_refs: tuple[EngramEvidenceRef, ...]
) -> EngramProvenanceReceipt:
    """Build one immutable Engram provenance receipt from validated dependencies."""
    try:
        return provenance_from_dependencies(dependencies, evidence_refs)
    except ValueError as exc:
        raise BrainValidationError("Engram dependency receipt is invalid") from exc


__all__ = ("dependency_receipt", "provenance_receipt")

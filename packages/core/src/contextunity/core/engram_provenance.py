"""Strict Engram evidence references and Brain-derived provenance receipts."""

from __future__ import annotations

import hashlib
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from ._cell_edge_models import (
    CellEdgeRevisionRef,
    ExecutionTraceArtifactCellEdgeEvidenceRef,
)
from .cell_source import CellSourceVisibility
from .engram_cache import EngramRedactionStatus, EngramSourceType
from .parsing import json_dumps
from .sdk.types import StrictPayloadModel
from .search_cells import CellVisibility, ScopePath, SearchScope, SourceType

ENGRAM_OWNER_RECEIPT_FORMAT_VERSION = "contextunity.engram-owner-receipt/v1"


class EngramEvidenceUuidRef(StrictPayloadModel):
    """Existing tenant-local owner references accepted by Engram curation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal[
        "brain_cell",
        "brain_synapse",
        "final_verdict",
        "execution_trace",
    ]
    id: UUID


class EngramDebugCaseEvidenceRef(StrictPayloadModel):
    """One UDB case with its immutable occurrence pin for Engram curation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["debug_case"]
    id: UUID
    occurrence_id: UUID


type EngramEvidenceRef = Annotated[
    EngramEvidenceUuidRef
    | EngramDebugCaseEvidenceRef
    | CellEdgeRevisionRef
    | ExecutionTraceArtifactCellEdgeEvidenceRef,
    Field(discriminator="kind"),
]


class EngramDependencyReceipt(StrictPayloadModel):
    """One current immutable Cell-manifest dependency accepted by Brain."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cell_id: UUID
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    source_id: UUID
    source_revision_id: UUID
    manifest_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    scope_path: ScopePath | None
    visibility: CellVisibility
    owner_user_id: str | None
    source_visibility: CellSourceVisibility = "tenant"
    redaction_status: EngramRedactionStatus = "not_redacted"
    source_type: SourceType = "manual"


class EngramEvidenceOwnerReceipt(StrictPayloadModel):
    """Brain-derived immutable owner resolution for one non-Cell Engram reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ref: EngramEvidenceRef
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_scope: SearchScope
    visibility: CellVisibility
    owner_user_id: str | None
    source_visibility: CellSourceVisibility
    owner_receipt_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def from_owner_resolution(
        cls,
        *,
        evidence_ref: EngramEvidenceRef,
        source_hash: str,
        source_scope: SearchScope,
        visibility: CellVisibility,
        owner_user_id: str | None,
        source_visibility: CellSourceVisibility,
    ) -> Self:
        """Create the receipt hash from the exact resolved owner state."""
        candidate = cls.model_construct(
            evidence_ref=evidence_ref,
            source_hash=source_hash,
            source_scope=source_scope,
            visibility=visibility,
            owner_user_id=owner_user_id,
            source_visibility=source_visibility,
            owner_receipt_hash="0" * 64,
        )
        return cls(
            evidence_ref=evidence_ref,
            source_hash=source_hash,
            source_scope=source_scope,
            visibility=visibility,
            owner_user_id=owner_user_id,
            source_visibility=source_visibility,
            owner_receipt_hash=candidate.canonical_owner_receipt_hash(),
        )

    def canonical_owner_receipt_hash(self) -> str:
        """Return the stable digest binding this evidence reference to its owner state."""
        body = self.model_dump(mode="json", exclude={"owner_receipt_hash"})
        encoded = json_dumps(
            {"format_version": ENGRAM_OWNER_RECEIPT_FORMAT_VERSION, "receipt": body},
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @model_validator(mode="after")
    def validate_owner_resolution(self) -> Self:
        """Reject receipt forms that do not carry a separately resolved owner state."""
        if not requires_engram_owner_receipt(self.evidence_ref):
            raise ValueError("Engram evidence reference does not require an owner receipt")
        if self.owner_receipt_hash != self.canonical_owner_receipt_hash():
            raise ValueError("Engram owner receipt hash is not canonical")
        return self


class EngramProvenanceReceipt(StrictPayloadModel):
    """Immutable owner-derived dependencies and non-Cell evidence receipts from Brain."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    dependency_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    dependency_ids: tuple[str, ...]
    dependencies: tuple[EngramDependencyReceipt, ...] = Field(min_length=1)
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...] = ()
    scope: SearchScope
    visibility: CellVisibility
    source_visibility: CellSourceVisibility = "tenant"
    redaction_status: EngramRedactionStatus = "not_redacted"
    source_type: EngramSourceType = "manual"

    @model_validator(mode="after")
    def validate_dependencies(self) -> Self:
        """Bind the public receipt to canonical dependency and owner-receipt projections."""
        dependency_ids = tuple(str(receipt.cell_id) for receipt in self.dependencies)
        if self.dependency_ids != dependency_ids or dependency_ids != tuple(sorted(set(dependency_ids))):
            raise ValueError("Engram provenance dependency ids must be canonical")
        owner_receipt_ids = tuple(engram_evidence_identity(receipt.evidence_ref) for receipt in self.owner_receipts)
        if owner_receipt_ids != tuple(sorted(set(owner_receipt_ids))):
            raise ValueError("Engram provenance owner receipt identities must be canonical")
        return self


def requires_engram_owner_receipt(reference: EngramEvidenceRef) -> bool:
    return reference.kind in {
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
        "execution_trace_artifact",
    }


def engram_evidence_identity(reference: EngramEvidenceRef) -> tuple[str, ...]:
    if reference.kind == "cell_edge_revision":
        return (reference.kind, str(reference.edge_id), str(reference.revision_id), reference.content_hash)
    if isinstance(reference, EngramDebugCaseEvidenceRef):
        return (reference.kind, str(reference.id), str(reference.occurrence_id))
    if isinstance(reference, EngramEvidenceUuidRef):
        return (reference.kind, str(reference.id))
    return (reference.kind, str(reference.artifact_ref))


__all__ = (
    "ENGRAM_OWNER_RECEIPT_FORMAT_VERSION",
    "EngramDependencyReceipt",
    "EngramDebugCaseEvidenceRef",
    "EngramEvidenceOwnerReceipt",
    "EngramEvidenceRef",
    "EngramEvidenceUuidRef",
    "EngramProvenanceReceipt",
    "engram_evidence_identity",
    "requires_engram_owner_receipt",
)

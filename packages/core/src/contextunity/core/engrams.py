"""Canonical strict contracts for curated Markdown Engrams."""

from __future__ import annotations

import hashlib
from enum import Enum
from typing import ClassVar, Self
from uuid import UUID

from pydantic import ConfigDict, Field, StrictBool, StrictFloat, StrictInt, field_validator, model_validator

from ._cell_edge_models import (
    CellEdgeRevisionRef,
    ExecutionTraceArtifactCellEdgeEvidenceRef,
    UuidCellEdgeEvidenceRef,
)
from .cell_source import CellSourceVisibility
from .engram_audience import EngramAudience
from .engram_cache import (
    EngramCacheStability,
    EngramRedactionStatus,
    EngramReviewerState,
    EngramSourceType,
    engram_cache_key,
)
from .engram_history import EngramHistoryEntry
from .engram_provenance import (
    EngramDebugCaseEvidenceRef,
    EngramDependencyReceipt,
    EngramEvidenceOwnerReceipt,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramProvenanceReceipt,
    engram_evidence_identity,
    requires_engram_owner_receipt,
)
from .engram_states import EngramGovernanceState, EngramMaterializationState
from .parsing import json_dumps
from .sdk.types import ContextUnitPayload, StrictPayloadModel
from .search_cells import CellVisibility, ScopePath, SearchScope

ENGRAM_MAX_MARKDOWN_BYTES = 256 * 1024
ENGRAM_MAX_LINKED_CELLS = 128
ENGRAM_MAX_EVIDENCE_REFS = 128


class EngramKind(str, Enum):
    """Closed curated Markdown categories."""

    TOPOLOGY = "topology"
    RUNBOOK = "runbook"
    ENTITY = "entity"
    DOCTRINE = "doctrine"
    SUMMARY = "summary"
    RETRIEVAL_INDEX = "retrieval_index"


class EngramEvidenceSnapshotPin(StrictPayloadModel):
    """One immutable evidence source hash captured before a deferred curation write."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ref: EngramEvidenceRef
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class EngramCommand(StrictPayloadModel):
    """Caller supplied data for one idempotent curated candidate."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_id: UUID
    markdown: str = Field(min_length=1)
    kind: EngramKind
    linked_cell_ids: tuple[UUID, ...] = Field(min_length=1, max_length=ENGRAM_MAX_LINKED_CELLS)
    evidence_refs: tuple[EngramEvidenceRef, ...] = Field(min_length=1, max_length=ENGRAM_MAX_EVIDENCE_REFS)
    expected_evidence_pins: tuple[EngramEvidenceSnapshotPin, ...] = Field(
        default=(), max_length=ENGRAM_MAX_EVIDENCE_REFS
    )
    submitted_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    target_scope: SearchScope = Field(default_factory=lambda: SearchScope(mode="tenant"))
    previous_engram_id: UUID | None = None
    expected_revision: StrictInt | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_command(self) -> Self:
        if len(self.markdown.encode("utf-8")) > ENGRAM_MAX_MARKDOWN_BYTES:
            raise ValueError("markdown exceeds the 256 KiB UTF-8 limit")
        if len(set(self.linked_cell_ids)) != len(self.linked_cell_ids):
            raise ValueError("linked_cell_ids must be unique")
        if len({engram_evidence_identity(reference) for reference in self.evidence_refs}) != len(self.evidence_refs):
            raise ValueError("evidence_refs must be unique")
        if self.expected_evidence_pins:
            pin_identities = tuple(engram_evidence_identity(pin.evidence_ref) for pin in self.expected_evidence_pins)
            evidence_identities = tuple(engram_evidence_identity(reference) for reference in self.evidence_refs)
            if len(set(pin_identities)) != len(pin_identities):
                raise ValueError("expected_evidence_pins must be unique")
            if pin_identities != evidence_identities:
                raise ValueError("expected_evidence_pins must exactly match evidence_refs in evidence order")
        if (self.previous_engram_id is None) != (self.expected_revision is None):
            raise ValueError("previous_engram_id and expected_revision must be paired")
        return self

    def canonical_digest(self) -> str:
        """Return the stable retry digest excluding the retry operation identifier."""
        body = self.model_dump(mode="json", exclude={"operation_id"})
        encoded = json_dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class ProposeEngramInput(StrictPayloadModel):
    """Caller-supplied candidate for a review-required Engram draft only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_id: UUID
    markdown: str = Field(min_length=1)
    kind: EngramKind
    linked_cell_ids: tuple[UUID, ...] = Field(min_length=1, max_length=ENGRAM_MAX_LINKED_CELLS)
    evidence_refs: tuple[EngramEvidenceRef, ...] = Field(min_length=1, max_length=ENGRAM_MAX_EVIDENCE_REFS)
    submitted_confidence: StrictFloat = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_proposal(self) -> Self:
        if len(self.markdown.encode("utf-8")) > ENGRAM_MAX_MARKDOWN_BYTES:
            raise ValueError("markdown exceeds the 256 KiB UTF-8 limit")
        if len(set(self.linked_cell_ids)) != len(self.linked_cell_ids):
            raise ValueError("linked_cell_ids must be unique")
        if len({engram_evidence_identity(reference) for reference in self.evidence_refs}) != len(self.evidence_refs):
            raise ValueError("evidence_refs must be unique")
        return self

    def canonical_digest(self) -> str:
        """Return the stable retry digest excluding the retry operation identifier."""
        body = self.model_dump(mode="json", exclude={"operation_id"})
        encoded = json_dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class _EngramTerminalTransitionInput(StrictPayloadModel):
    """Shared identity for one Curator-selected terminal transition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    _transition: ClassVar[str]

    operation_id: UUID
    engram_id: UUID
    expected_revision: StrictInt = Field(ge=1)

    def canonical_digest(self) -> str:
        """Return a retry digest bound to this closed terminal operation."""
        body = self.model_dump(mode="json", exclude={"operation_id"})
        encoded = json_dumps({"transition": self._transition, **body}, sort_keys=True, ensure_ascii=False).encode(
            "utf-8"
        )
        return hashlib.sha256(encoded).hexdigest()


class ArchiveEngramInput(_EngramTerminalTransitionInput):
    """Internal Curator command that terminally archives one Engram."""

    _transition = "archive"


class RejectEngramInput(_EngramTerminalTransitionInput):
    """Internal Curator command that terminally rejects one draft Engram."""

    _transition = "reject"


class EngramEligibilityDecision(StrictPayloadModel):
    """Owner-derived admission decision for one immutable materialization."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    eligible: StrictBool
    reason: str
    policy_version: str


class EngramRecord(StrictPayloadModel):
    """Authorized immutable Engram revision returned by Brain."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    revision: StrictInt = Field(ge=1)
    kind: EngramKind
    markdown: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    materialization_state: EngramMaterializationState
    governance_state: EngramGovernanceState
    eligibility: EngramEligibilityDecision
    submitted_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    effective_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    cap_policy_version: str
    scope_path: ScopePath | None
    visibility: CellVisibility
    source_visibility: CellSourceVisibility = "tenant"
    redaction_status: EngramRedactionStatus = "not_redacted"
    source_type: EngramSourceType = "manual"
    reviewer_state: EngramReviewerState = "not_required"
    cache_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    cache_scope: SearchScope
    cache_stability: EngramCacheStability = "source_bound"
    linked_cell_ids: tuple[UUID, ...]
    evidence_refs: tuple[EngramEvidenceRef, ...]
    provenance: EngramProvenanceReceipt

    @field_validator("revision", mode="before")
    @classmethod
    def normalize_protobuf_revision(cls, value: object) -> object:
        """Accept protobuf Struct's integral number without scalar coercion."""
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    @model_validator(mode="after")
    def validate_provenance(self) -> Self:
        """Reject persistence rows whose public and immutable receipts disagree."""
        if hashlib.sha256(self.markdown.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("Engram content hash does not match canonical Markdown")
        if self.source_hash != self.provenance.source_hash:
            raise ValueError("Engram source hash does not match provenance")
        if self.scope_path != self.provenance.scope.path:
            raise ValueError("Engram scope path does not match provenance")
        if self.visibility != self.provenance.visibility:
            raise ValueError("Engram visibility does not match provenance")
        if self.source_visibility != self.provenance.source_visibility:
            raise ValueError("Engram source visibility does not match provenance")
        if self.redaction_status != self.provenance.redaction_status:
            raise ValueError("Engram redaction status does not match provenance")
        if self.source_type != self.provenance.source_type or self.cache_scope != self.provenance.scope:
            raise ValueError("Engram canonical metadata does not match provenance")
        if self.cache_key != engram_cache_key(
            content_hash=self.content_hash,
            source_hash=self.source_hash,
            scope=self.cache_scope,
            visibility=self.visibility,
            source_visibility=self.source_visibility,
            redaction_status=self.redaction_status,
            source_type=self.source_type,
            reviewer_state=self.reviewer_state,
        ):
            raise ValueError("Engram cache key does not match canonical metadata")
        if self.reviewer_state != (
            "pending" if self.materialization_state is EngramMaterializationState.DRAFT else "not_required"
        ):
            raise ValueError("Engram reviewer state does not match materialization")
        allowed_pairs: dict[EngramMaterializationState, frozenset[EngramGovernanceState]] = {
            EngramMaterializationState.DRAFT: frozenset({EngramGovernanceState.REVIEW_REQUIRED}),
            EngramMaterializationState.ACTIVE: frozenset(
                {EngramGovernanceState.PROVISIONAL, EngramGovernanceState.BLOCKED}
            ),
            EngramMaterializationState.SUPERSEDED: frozenset(
                {EngramGovernanceState.PROVISIONAL, EngramGovernanceState.BLOCKED}
            ),
            EngramMaterializationState.ARCHIVED: frozenset(
                {
                    EngramGovernanceState.PROVISIONAL,
                    EngramGovernanceState.REVIEW_REQUIRED,
                    EngramGovernanceState.BLOCKED,
                }
            ),
            EngramMaterializationState.REJECTED: frozenset(
                {EngramGovernanceState.REVIEW_REQUIRED, EngramGovernanceState.BLOCKED}
            ),
        }
        if self.governance_state not in allowed_pairs[self.materialization_state]:
            raise ValueError("Engram materialization and governance states are incompatible")
        eligible = (
            self.materialization_state is EngramMaterializationState.ACTIVE
            and self.governance_state is EngramGovernanceState.PROVISIONAL
        )
        if self.eligibility.eligible != eligible:
            raise ValueError("Engram eligibility does not match lifecycle governance")
        if self.effective_confidence > min(self.submitted_confidence, 0.5):
            raise ValueError("Engram effective confidence exceeds its admitted cap")
        expected_owner_receipt_ids = tuple(
            sorted(
                engram_evidence_identity(reference)
                for reference in self.evidence_refs
                if requires_engram_owner_receipt(reference)
            )
        )
        actual_owner_receipt_ids = tuple(
            engram_evidence_identity(receipt.evidence_ref) for receipt in self.provenance.owner_receipts
        )
        if expected_owner_receipt_ids != actual_owner_receipt_ids:
            raise ValueError("Engram non-Cell evidence references do not match owner receipts")
        return self


class EngramQuery(StrictPayloadModel):
    """Bounded read selector; tenant and effective scope remain authenticated context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    limit: StrictInt = Field(default=100, ge=1, le=100)
    scope: SearchScope | None = None
    audience: EngramAudience | None = None


class EngramHistoryQuery(StrictPayloadModel):
    """Internal-only bounded selector for one authorized Engram aggregate history."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    limit: StrictInt = Field(default=100, ge=1, le=100)


def encode_engram_command(command: EngramCommand) -> ContextUnitPayload:
    """Encode one strict ContextUnit payload."""
    return command.model_dump(mode="json")


def decode_engram_command(payload: ContextUnitPayload) -> EngramCommand:
    """Decode one strict ContextUnit payload."""
    return EngramCommand.model_validate(payload)


def encode_propose_engram_input(proposal: ProposeEngramInput) -> ContextUnitPayload:
    """Encode one strict review-required draft proposal payload."""
    return proposal.model_dump(mode="json")


def decode_propose_engram_input(payload: ContextUnitPayload) -> ProposeEngramInput:
    """Decode one strict review-required draft proposal payload."""
    return ProposeEngramInput.model_validate(payload)


def encode_engram_record(record: EngramRecord) -> ContextUnitPayload:
    """Encode one authorized read or mutation receipt."""
    return record.model_dump(mode="json")


def decode_engram_record(payload: ContextUnitPayload) -> EngramRecord:
    """Decode one authorized Engram record."""
    return EngramRecord.model_validate(payload)


__all__ = (
    "ArchiveEngramInput",
    "CellEdgeRevisionRef",
    "EngramAudience",
    "ENGRAM_MAX_EVIDENCE_REFS",
    "ENGRAM_MAX_LINKED_CELLS",
    "ENGRAM_MAX_MARKDOWN_BYTES",
    "EngramCommand",
    "EngramDependencyReceipt",
    "EngramDebugCaseEvidenceRef",
    "EngramEvidenceOwnerReceipt",
    "EngramEvidenceSnapshotPin",
    "EngramEligibilityDecision",
    "EngramEvidenceRef",
    "EngramEvidenceUuidRef",
    "EngramHistoryEntry",
    "EngramHistoryQuery",
    "EngramKind",
    "EngramGovernanceState",
    "EngramMaterializationState",
    "EngramProvenanceReceipt",
    "EngramQuery",
    "EngramRecord",
    "ExecutionTraceArtifactCellEdgeEvidenceRef",
    "ProposeEngramInput",
    "RejectEngramInput",
    "UuidCellEdgeEvidenceRef",
    "decode_engram_command",
    "decode_propose_engram_input",
    "decode_engram_record",
    "encode_engram_command",
    "encode_propose_engram_input",
    "encode_engram_record",
    "engram_evidence_identity",
    "requires_engram_owner_receipt",
)

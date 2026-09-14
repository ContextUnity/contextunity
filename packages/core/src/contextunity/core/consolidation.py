"""Closed transport contracts for Brain-owned consolidation runs."""

from __future__ import annotations

import hashlib
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, StrictFloat, model_validator

from .consolidation_lifecycle import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationActivity,
    ConsolidationActivityFailure,
    ConsolidationActivityNoChangeReason,
    ConsolidationActivitySlot,
    ConsolidationActivityState,
    ConsolidationCurationLifecycle,
    ConsolidationCurationState,
    ConsolidationPlanningState,
    ConsolidationRunLifecycle,
    GraphFanInRef,
)
from .engrams import EngramEvidenceRef, EngramKind
from .parsing import json_dumps
from .sdk.types import StrictPayloadModel
from .search_cells import SearchScope

CONSOLIDATION_MAX_EVIDENCE_REFS = 64
CONSOLIDATION_MAX_REDACTED_ANALYSIS_CHARS = 8_192
CONSOLIDATION_MAX_ACTIVITY_OUTPUT_CHARS, CONSOLIDATION_MAX_DRAFT_MARKDOWN_CHARS = 8_192, 65_536
ConsolidationRunStatus = Literal[
    "gate_off",
    "planned",
    "dispatch_pending",
    "running",
    "no_change",
    "review_required",
    "failed",
    "committed",
    "projection_failed",
]
ConsolidationProjectionStatus = Literal[
    "generated",
    "fidelity_failed",
    "fallback_used",
    "regenerated",
]
ConsolidationProjectionPinState = Literal[
    "pin_set",
    "pin_degraded",
    "pin_stale",
    "pin_refreshed",
]
_CONSOLIDATION_WORKER_RESULT_STATUS_REASONS: frozenset[tuple[str, str]] = frozenset(
    {
        ("gate_off", "worker_gate_off"),
        ("no_change", "insufficient_evidence"),
        ("failed", "worker_execution_failed"),
        ("draft_ready", "draft_compiled"),
    }
)


class ConsolidationEvidenceWindow(StrictPayloadModel):
    """Bounded BrainDreamer selection window for one consolidation request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_candidates: int = Field(default=32, ge=1, le=CONSOLIDATION_MAX_EVIDENCE_REFS)


class ConsolidationEvidenceSnapshotEntry(StrictPayloadModel):
    """Brain-resolved, redacted evidence made available to Worker analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ref: EngramEvidenceRef
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    redacted_analysis: str = Field(min_length=1, max_length=CONSOLIDATION_MAX_REDACTED_ANALYSIS_CHARS)

    @model_validator(mode="after")
    def _bind_redacted_analysis(self) -> "ConsolidationEvidenceSnapshotEntry":
        """Make the Worker-visible evidence bytes tamper-evident at the transport seam."""
        if hashlib.sha256(self.redacted_analysis.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("consolidation snapshot content_hash must match redacted_analysis")
        return self


class ConsolidationEvidenceSnapshot(StrictPayloadModel):
    """Immutable Brain-prepared evidence and deterministic Worker fan-in plan."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot_id: UUID
    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    request_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    entries: tuple[ConsolidationEvidenceSnapshotEntry, ...] = Field(
        min_length=1,
        max_length=CONSOLIDATION_MAX_EVIDENCE_REFS,
    )
    expected_slots: tuple[ConsolidationActivitySlot, ...] = CONSOLIDATION_ACTIVITY_SLOTS

    @model_validator(mode="after")
    def _validate_snapshot(self) -> "ConsolidationEvidenceSnapshot":
        """Keep evidence identity and deterministic fan-in slots closed and exact."""
        encoded = tuple(
            json_dumps(entry.evidence_ref.model_dump(mode="json"), sort_keys=True) for entry in self.entries
        )
        if len(set(encoded)) != len(encoded):
            raise ValueError("consolidation snapshot evidence_refs must be unique")
        if self.expected_slots != CONSOLIDATION_ACTIVITY_SLOTS:
            raise ValueError("consolidation snapshot expected_slots must be exactly the activity slots")
        return self


class ConsolidationActivityResult(StrictPayloadModel):
    """One deterministic, redacted Worker branch output and its fan-in reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: UUID
    slot_id: ConsolidationActivitySlot
    payload_ref: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    redacted_output: str = Field(min_length=1, max_length=CONSOLIDATION_MAX_ACTIVITY_OUTPUT_CHARS)

    @model_validator(mode="after")
    def _bind_redacted_output(self) -> "ConsolidationActivityResult":
        if hashlib.sha256(self.redacted_output.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("consolidation activity content_hash must match redacted_output")
        return self

    def fan_in_ref(self) -> GraphFanInRef:
        return GraphFanInRef(
            run_id=self.run_id,
            tenant_id=self.tenant_id,
            slot_id=self.slot_id,
            payload_ref=self.payload_ref,
            content_hash=self.content_hash,
        )


class ConsolidationDraft(StrictPayloadModel):
    """Bounded Worker proposal for Brain re-resolution; it contains no memory command."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: UUID
    markdown: str = Field(min_length=1, max_length=CONSOLIDATION_MAX_DRAFT_MARKDOWN_CHARS)
    activity_results: tuple[ConsolidationActivityResult, ...] = Field(min_length=4, max_length=4)
    fan_in_refs: tuple[GraphFanInRef, ...] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def _bind_closed_fan_in(self) -> "ConsolidationDraft":
        result_slots = tuple(result.slot_id for result in self.activity_results)
        ref_slots = tuple(reference.slot_id for reference in self.fan_in_refs)
        if result_slots != CONSOLIDATION_ACTIVITY_SLOTS or ref_slots != CONSOLIDATION_ACTIVITY_SLOTS:
            raise ValueError("consolidation draft fan-in must contain every activity slot exactly once")
        expected = tuple(result.fan_in_ref() for result in self.activity_results)
        if self.fan_in_refs != expected or self.markdown != self.activity_results[2].redacted_output:
            raise ValueError("consolidation draft must match exact fan-in activity outputs")
        owner_fence = (self.run_id, self.tenant_id, self.project_id, self.plan_digest)
        for result in self.activity_results:
            if result.snapshot_id != self.snapshot_id:
                raise ValueError("consolidation draft rejects stale or expired activity output from another snapshot")
            if (result.run_id, result.tenant_id, result.project_id, result.plan_digest) != owner_fence:
                raise ValueError("consolidation draft activity output must match the draft owner fence")
        return self


class ConsolidationRequest(StrictPayloadModel):
    """Caller intent for one idempotent Brain-owned consolidation run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_id: UUID
    scope: SearchScope
    evidence_refs: tuple[EngramEvidenceRef, ...] = Field(
        default=(),
        max_length=CONSOLIDATION_MAX_EVIDENCE_REFS,
    )
    evidence_window: ConsolidationEvidenceWindow = Field(default_factory=ConsolidationEvidenceWindow)
    kind: EngramKind = EngramKind.SUMMARY
    submitted_confidence: StrictFloat = Field(default=0.5, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _unique_evidence_refs(self) -> "ConsolidationRequest":
        """Reject duplicate closed evidence identities before Brain planning."""
        encoded = tuple(json_dumps(ref.model_dump(mode="json"), sort_keys=True) for ref in self.evidence_refs)
        if len(set(encoded)) != len(encoded):
            raise ValueError("consolidation evidence_refs must be unique")
        return self

    def canonical_digest(self) -> str:
        """Return the stable replay digest excluding the caller retry identifier."""
        payload = self.model_dump(mode="json", exclude={"operation_id"})
        return hashlib.sha256(json_dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


class ConsolidationEngramRef(StrictPayloadModel):
    """Exact immutable pins for one Curator-committed BrainEngram revision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    revision: int = Field(ge=1)
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConsolidationProjectionResult(StrictPayloadModel):
    """Durable status for the disposable View outcome under exact parent pins."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parent: ConsolidationEngramRef
    status: ConsolidationProjectionStatus
    pin_state: ConsolidationProjectionPinState


class ConsolidationJob(StrictPayloadModel):
    """Immutable Brain-issued Worker input with no evidence-resolution authority."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    request: ConsolidationRequest
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot: ConsolidationEvidenceSnapshot | None = None

    @model_validator(mode="after")
    def _bind_plan_and_snapshot(self) -> "ConsolidationJob":
        """Require Worker evidence to be the exact Brain-materialized snapshot."""
        if self.plan_digest != self.request.canonical_digest():
            raise ValueError("consolidation job plan_digest must match the request")
        if not self.request.evidence_refs:
            if self.snapshot is not None:
                raise ValueError("empty-evidence request cannot carry a consolidation snapshot")
            return self
        if self.snapshot is None:
            raise ValueError("consolidation job with evidence requires a snapshot")
        if self.snapshot.run_id != self.run_id:
            raise ValueError("consolidation job snapshot run_id must match the job")
        if self.snapshot.tenant_id != self.tenant_id:
            raise ValueError("consolidation job snapshot tenant_id must match the job")
        if self.snapshot.project_id != self.project_id:
            raise ValueError("consolidation job snapshot project_id must match the job")
        if self.snapshot.request_digest != self.plan_digest:
            raise ValueError("consolidation job snapshot request_digest must match the job")
        request_refs = {json_dumps(ref.model_dump(mode="json"), sort_keys=True) for ref in self.request.evidence_refs}
        snapshot_refs = {
            json_dumps(entry.evidence_ref.model_dump(mode="json"), sort_keys=True) for entry in self.snapshot.entries
        }
        if snapshot_refs != request_refs:
            raise ValueError("consolidation job snapshot evidence_refs must exactly match the request")
        return self


class ConsolidationWorkerResult(StrictPayloadModel):
    """Untrusted bounded Worker outcome tied to one Brain-owned run and plan."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["gate_off", "no_change", "failed", "draft_ready"]
    reason: Literal["worker_gate_off", "insufficient_evidence", "worker_execution_failed", "draft_compiled"]
    draft: ConsolidationDraft | None = None

    @model_validator(mode="after")
    def _bind_draft(self) -> "ConsolidationWorkerResult":
        if not consolidation_worker_result_has_expected_status_reason(self):
            raise ValueError("consolidation worker result reason must match its status")
        if self.status == "draft_ready":
            if self.draft is None:
                raise ValueError("draft_ready consolidation result requires a draft")
            if (self.draft.run_id, self.draft.plan_digest) != (self.run_id, self.plan_digest):
                raise ValueError("consolidation result draft must match the run and plan")
        elif self.draft is not None:
            raise ValueError("only a draft_ready consolidation result may carry a draft")
        return self


def consolidation_worker_result_has_expected_status_reason(result: object) -> bool:
    """Validate the terminal status/reason pair even when an adapter bypassed Pydantic construction."""
    if not isinstance(result, ConsolidationWorkerResult):
        return False
    status = result.__dict__.get("status")
    reason = result.__dict__.get("reason")
    return (
        isinstance(status, str)
        and isinstance(reason, str)
        and (status, reason) in _CONSOLIDATION_WORKER_RESULT_STATUS_REASONS
    )


class ConsolidationRun(StrictPayloadModel):
    """Redacted durable status returned by Brain for one owned consolidation run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    operation_id: UUID
    request_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: ConsolidationRunStatus
    scope: SearchScope
    awaiting_resume: bool = False
    reason: str | None = Field(default=None, max_length=256)
    worker_workflow_id: str | None = Field(default=None, max_length=256)
    worker_run_id: str | None = Field(default=None, max_length=256)
    engram: ConsolidationEngramRef | None = None
    projection: ConsolidationProjectionResult | None = None
    udb_case_id: UUID | None = None
    lifecycle: ConsolidationRunLifecycle | None = None

    @model_validator(mode="after")
    def _validate_terminal_receipts(self) -> "ConsolidationRun":
        """Keep public terminal state aligned with durable result references."""
        if self.status in {"committed", "projection_failed"} and self.engram is None:
            raise ValueError("committed consolidation status requires an Engram reference")
        if self.projection is not None and self.engram != self.projection.parent:
            raise ValueError("projection parent must match the committed Engram reference")
        if self.status in {"gate_off", "no_change"} and self.worker_workflow_id is not None:
            raise ValueError("non-dispatch consolidation status cannot carry a Worker workflow")
        if self.lifecycle is not None and (
            self.lifecycle.run_id != self.run_id or self.lifecycle.plan_digest != self.request_digest
        ):
            raise ValueError("consolidation lifecycle must match the run identity and plan")
        return self


class ConsolidationRunExplanation(StrictPayloadModel):
    """Read-only status explanation that never triggers consolidation effects."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run: ConsolidationRun
    next_action: Literal["none", "resume_start"]


def encode_consolidation_request(request: ConsolidationRequest) -> dict[str, object]:
    """Encode a validated consolidation request for a ContextUnit payload."""
    return request.model_dump(mode="json")


def decode_consolidation_request(payload: object) -> ConsolidationRequest:
    """Decode untrusted ContextUnit payload data before Brain authorization."""
    return ConsolidationRequest.model_validate(payload)


def encode_consolidation_run(run: ConsolidationRun) -> dict[str, object]:
    """Encode a redacted durable run result for a ContextUnit payload."""
    return run.model_dump(mode="json")


def decode_consolidation_run(payload: object) -> ConsolidationRun:
    """Decode one Brain run result received through the public SDK."""
    return ConsolidationRun.model_validate(payload)


def encode_consolidation_run_explanation(
    explanation: ConsolidationRunExplanation,
) -> dict[str, object]:
    """Encode the read-only explain DTO for a ContextUnit payload."""
    return explanation.model_dump(mode="json")


def decode_consolidation_run_explanation(payload: object) -> ConsolidationRunExplanation:
    """Decode the read-only explain DTO returned by Brain."""
    return ConsolidationRunExplanation.model_validate(payload)


__all__ = (
    "CONSOLIDATION_ACTIVITY_SLOTS",
    "CONSOLIDATION_MAX_ACTIVITY_OUTPUT_CHARS",
    "CONSOLIDATION_MAX_DRAFT_MARKDOWN_CHARS",
    "CONSOLIDATION_MAX_EVIDENCE_REFS",
    "CONSOLIDATION_MAX_REDACTED_ANALYSIS_CHARS",
    "ConsolidationActivity",
    "ConsolidationActivityFailure",
    "ConsolidationActivityNoChangeReason",
    "ConsolidationActivitySlot",
    "ConsolidationActivityState",
    "ConsolidationActivityResult",
    "ConsolidationDraft",
    "ConsolidationEngramRef",
    "ConsolidationEvidenceSnapshot",
    "ConsolidationEvidenceSnapshotEntry",
    "ConsolidationEvidenceWindow",
    "GraphFanInRef",
    "ConsolidationJob",
    "ConsolidationProjectionPinState",
    "ConsolidationProjectionResult",
    "ConsolidationProjectionStatus",
    "ConsolidationCurationLifecycle",
    "ConsolidationCurationState",
    "ConsolidationPlanningState",
    "ConsolidationRequest",
    "ConsolidationRun",
    "ConsolidationRunLifecycle",
    "ConsolidationRunExplanation",
    "ConsolidationRunStatus",
    "ConsolidationWorkerResult",
    "consolidation_worker_result_has_expected_status_reason",
    "decode_consolidation_request",
    "decode_consolidation_run",
    "decode_consolidation_run_explanation",
    "encode_consolidation_request",
    "encode_consolidation_run",
    "encode_consolidation_run_explanation",
)

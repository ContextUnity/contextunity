"""Closed control and verdict evidence for terminal execution traces."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from contextunity.core.sdk.types import (
    BrainReadDepth,
    BrainReadEvidenceOutcome,
    BrainReadKind,
    GraphFirstRetrievalExplanationWire,
    StrictPayloadModel,
)
from pydantic import Field, model_validator


class ToolEffectReceiptPayload(StrictPayloadModel):
    """Closed terminal projection of one Router-owned tool effect receipt."""

    receipt_id: UUID
    operation_id: UUID
    idempotency_key: UUID
    effect_state: Literal["not_started", "committed", "unknown", "compensated"]
    replay_safe: bool
    adapter_id: str = Field(min_length=1, max_length=128, pattern=r"[A-Za-z0-9][A-Za-z0-9._:@/-]*")
    capability_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"[A-Za-z0-9][A-Za-z0-9._:@/-]*",
    )
    effect_or_result_hash: str = Field(pattern=r"[0-9a-f]{64}")

    @model_validator(mode="after")
    def _validate_replay_safety(self) -> "ToolEffectReceiptPayload":
        if self.replay_safe and self.effect_state != "not_started":
            raise ValueError("only not_started effects may be replay-safe")
        return self


class GraphCycleEvidencePayload(StrictPayloadModel):
    """One graph-cycle identity, distinct from node-attempt evidence."""

    cycle_id: UUID
    sequence: int = Field(ge=0)


class ChronosDecisionPayload(StrictPayloadModel):
    """Closed in-GraphRun RouterChronos decision."""

    run_id: UUID
    sequence: int = Field(ge=0)
    kind: Literal[
        "run_started",
        "schedule_eligible",
        "deadline_expired",
        "node_attempt_budget_exhausted",
        "graph_cycle_budget_exhausted",
    ]
    elapsed_ms: int = Field(ge=0)
    deadline_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _validate_deadline_decision(self) -> "ChronosDecisionPayload":
        if self.kind == "deadline_expired" and self.elapsed_ms < self.deadline_ms:
            raise ValueError("deadline decision precedes resolved deadline")
        return self


class BrainReadEvidencePayload(StrictPayloadModel):
    """Closed raw-content-free Brain-read control outcome."""

    query_kind: BrainReadKind
    requested_depth: BrainReadDepth
    effective_depth: BrainReadDepth
    outcome: BrainReadEvidenceOutcome
    degraded: bool
    queue_wait_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    retryable: bool
    fault_ref: UUID | None = None
    retrieval_explanation: GraphFirstRetrievalExplanationWire | None = None

    @model_validator(mode="after")
    def _validate_fault_reference(self) -> "BrainReadEvidencePayload":
        negative = self.degraded or self.outcome in (
            "queue_full",
            "deadline_exceeded",
            "brain_unavailable",
        )
        if negative != (self.fault_ref is not None):
            raise ValueError("negative Brain-read outcomes require exactly one fault_ref")
        if (self.query_kind == "graph_first") != (self.retrieval_explanation is not None):
            raise ValueError("graph-first reads require exactly one retrieval explanation")
        return self


class TraceControlEvidencePayload(StrictPayloadModel):
    """Bounded raw-content-free control evidence persisted with one Trace."""

    node_attempts: int = Field(ge=0)
    failed_node_attempts: int = Field(ge=0)
    model_attempts: int = Field(ge=0)
    failed_model_attempts: int = Field(ge=0)
    tool_attempts: int = Field(ge=0)
    failed_tool_attempts: int = Field(ge=0)
    graph_cycles: int = Field(ge=0)
    contribution_refs: list[UUID] = Field(default_factory=list, max_length=64)
    invalid_contribution_refs: list[UUID] = Field(default_factory=list, max_length=64)
    fault_refs: list[UUID] = Field(default_factory=list, max_length=64)
    effect_receipt_refs: list[UUID] = Field(default_factory=list, max_length=64)
    effect_receipts: list[ToolEffectReceiptPayload] = Field(default_factory=list, max_length=64)
    fan_in_refs: list[UUID] = Field(default_factory=list, max_length=64)
    graph_cycle_refs: list[GraphCycleEvidencePayload] = Field(default_factory=list, max_length=64)
    chronos_decisions: list[ChronosDecisionPayload] = Field(default_factory=list, max_length=64)
    brain_reads: list[BrainReadEvidencePayload] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def _validate_control_evidence(self) -> "TraceControlEvidencePayload":
        attempt_groups = (
            (self.node_attempts, self.failed_node_attempts),
            (self.model_attempts, self.failed_model_attempts),
            (self.tool_attempts, self.failed_tool_attempts),
        )
        if any(failed > total for total, failed in attempt_groups):
            raise ValueError("failed attempts cannot exceed total attempts")
        ref_groups = (
            self.contribution_refs,
            self.invalid_contribution_refs,
            self.fault_refs,
            self.effect_receipt_refs,
            self.fan_in_refs,
        )
        if any(len(refs) != len(set(refs)) for refs in ref_groups):
            raise ValueError("control evidence references must be unique")
        receipt_ids = [receipt.receipt_id for receipt in self.effect_receipts]
        idempotency_keys = [receipt.idempotency_key for receipt in self.effect_receipts]
        if len(receipt_ids) != len(set(receipt_ids)) or len(idempotency_keys) != len(
            set(idempotency_keys)
        ):
            raise ValueError("effect receipts must have unique receipt and idempotency identities")
        if not set(receipt_ids).issubset(self.effect_receipt_refs):
            raise ValueError("effect receipt payload is missing its control evidence reference")
        cycle_ids = [cycle.cycle_id for cycle in self.graph_cycle_refs]
        if len(cycle_ids) != len(set(cycle_ids)):
            raise ValueError("graph cycle identities must be unique")
        if self.graph_cycle_refs and len(self.graph_cycle_refs) != self.graph_cycles:
            raise ValueError("graph cycle identity count does not match graph_cycles")
        decision_sequences = [decision.sequence for decision in self.chronos_decisions]
        if decision_sequences != list(range(len(decision_sequences))):
            raise ValueError("RouterChronos decisions must have contiguous canonical order")
        if any(
            evidence.fault_ref is not None and evidence.fault_ref not in self.fault_refs
            for evidence in self.brain_reads
        ):
            raise ValueError("Brain-read fault_ref must be present in control fault_refs")
        return self


class FinalVerdictPayload(StrictPayloadModel):
    """Brain-validated terminal decision; contains no Q mutation instruction."""

    verdict_digest: str = Field(pattern=r"[0-9a-f]{64}")
    terminal_status: Literal["succeeded", "failed", "cancelled"]
    terminal_reason: Literal[
        "verified_success",
        "failed",
        "blocked",
        "budget_exhausted",
        "cancelled",
        "human_review_required",
        "replan_requested",
    ]
    verifier_ref: str = Field(min_length=1, max_length=128)
    verifier_evidence_refs: list[str] = Field(min_length=1, max_length=64)
    fault_class: (
        Literal["agent_fault", "infra_fault", "upstream_fault", "policy_fault", "reference_fault"]
        | None
    ) = None
    attribution_candidates: list[UUID] = Field(default_factory=list, max_length=64)
    node_attempts: int = Field(ge=0)
    model_attempts: int = Field(ge=0)
    tool_attempts: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_micros: int = Field(ge=0)
    duration_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _bounded_refs(self) -> "FinalVerdictPayload":
        if len(self.verifier_evidence_refs) != len(set(self.verifier_evidence_refs)):
            raise ValueError("FinalVerdict verifier refs must be unique")
        if len(self.attribution_candidates) != len(set(self.attribution_candidates)):
            raise ValueError("FinalVerdict attribution candidates must be unique")
        return self


__all__ = [
    "BrainReadEvidencePayload",
    "ChronosDecisionPayload",
    "FinalVerdictPayload",
    "GraphCycleEvidencePayload",
    "ToolEffectReceiptPayload",
    "TraceControlEvidencePayload",
]

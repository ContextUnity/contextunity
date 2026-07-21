"""Pure bounded RouterCensor policy decisions for one secured GraphRun.

This module owns no I/O and reads no graph payloads or durable Trace state.  Its
caller must resolve a closed policy and immutable, raw-content-free evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from contextunity.router.modules.observability.evidence_validation import (
    MAX_EVIDENCE_REFS,
    validate_canonical_identifier,
    validate_evidence_total,
    validate_uuid,
)
from contextunity.router.modules.observability.run_evidence import (
    ControlAction,
    ControlEvidenceSnapshot,
    EffectReceiptRef,
    EvidenceHash,
    FaultRef,
    PlanCorrelation,
    VerdictReason,
)

type ReferenceIntegrity = Literal["verified", "missing", "mismatch", "stale"]

_CONTROL_ACTIONS: frozenset[str] = frozenset(
    {
        "continue",
        "degrade",
        "retry",
        "request_replan",
        "abort_soft",
        "abort_hard",
        "request_human_review",
    }
)


@dataclass(frozen=True, slots=True)
class GraphRunControlPolicy:
    """Resolved C0∩C1 ceilings and closed action set for one GraphRun."""

    policy_version: str
    policy_digest: EvidenceHash
    verifier_ref: str
    max_provider_attempts: int
    max_node_attempts: int
    max_graph_cycles: int
    max_side_effect_attempts: int
    max_input_tokens: int
    max_output_tokens: int
    max_cost_micros: int
    max_wall_time_ms: int
    stagnation_window: int
    low_q_threshold: float
    allowed_actions: frozenset[ControlAction]

    def __post_init__(self) -> None:
        validate_canonical_identifier(self.policy_version, field_name="control policy version")
        validate_canonical_identifier(self.verifier_ref, field_name="control verifier_ref")
        positive_bounds = (
            self.max_provider_attempts,
            self.max_node_attempts,
            self.max_graph_cycles,
            self.max_side_effect_attempts,
            self.max_input_tokens,
            self.max_output_tokens,
            self.max_cost_micros,
            self.max_wall_time_ms,
            self.stagnation_window,
        )
        for value in positive_bounds:
            validate_evidence_total(value, field_name="control policy bound")
            if value < 1:
                raise ValueError("control policy bounds must be positive")
        if not 0.0 <= self.low_q_threshold <= 1.0:
            raise ValueError("low_q_threshold must be between zero and one")
        if not self.allowed_actions or not set(self.allowed_actions).issubset(_CONTROL_ACTIONS):
            raise ValueError("control policy contains unsupported actions")
        if "abort_hard" not in self.allowed_actions:
            raise ValueError("control policy must retain abort_hard fail-closed action")


@dataclass(frozen=True, slots=True)
class CensorFaultEvidence:
    """Bounded UDB case projection used by RouterCensor."""

    fault_ref: FaultRef
    fault_class: str
    retryable: bool
    recurrence_count: int
    current_attempt: bool = False

    def __post_init__(self) -> None:
        validate_canonical_identifier(self.fault_class, field_name="fault_class")
        validate_evidence_total(self.recurrence_count, field_name="fault recurrence_count")
        if self.recurrence_count < 1:
            raise ValueError("fault recurrence_count must be positive")


@dataclass(frozen=True, slots=True)
class SynapseQEvidence:
    """Bounded BrainSynapse Q projection with no action or context payload."""

    synapse_id: UUID
    q_composite: float

    def __post_init__(self) -> None:
        validate_uuid(self.synapse_id, field_name="synapse_id")
        if not 0.0 <= self.q_composite <= 1.0:
            raise ValueError("synapse q_composite must be between zero and one")


@dataclass(frozen=True, slots=True)
class CoordinationSummary:
    """Closed Task-DAG slot summary; never a Blackboard payload projection."""

    expected_slots: int
    received_slots: int
    missing_slots: int
    integrity_verified: bool

    def __post_init__(self) -> None:
        for value in (self.expected_slots, self.received_slots, self.missing_slots):
            validate_evidence_total(value, field_name="coordination slot count")
        if self.received_slots + self.missing_slots != self.expected_slots:
            raise ValueError("coordination slot counts are inconsistent")


@dataclass(frozen=True, slots=True)
class ResolvedControlEvidence:
    """Immutable evidence bundle resolved at the secured Router boundary."""

    run_id: UUID
    snapshot: ControlEvidenceSnapshot
    faults: tuple[CensorFaultEvidence, ...] = ()
    synapses: tuple[SynapseQEvidence, ...] = ()
    coordination: CoordinationSummary | None = None
    reference_integrity: ReferenceIntegrity = "verified"
    plan_correlation: PlanCorrelation | None = None
    failed_task_ids: tuple[str, ...] = ()
    stalled_task_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_uuid(self.run_id, field_name="control evidence run_id")
        if len(self.faults) > MAX_EVIDENCE_REFS or len(self.synapses) > MAX_EVIDENCE_REFS:
            raise ValueError("control evidence exceeds bounded external evidence capacity")
        if self.reference_integrity not in {"verified", "missing", "mismatch", "stale"}:
            raise ValueError("unsupported reference integrity state")
        for field_name, values in (
            ("failed_task_ids", self.failed_task_ids),
            ("stalled_task_ids", self.stalled_task_ids),
        ):
            if len(values) > MAX_EVIDENCE_REFS:
                raise ValueError(f"{field_name} exceeds bounded capacity")
            for value in values:
                validate_canonical_identifier(value, field_name=field_name)


@dataclass(frozen=True, slots=True)
class ReplanRequest:
    """Terminal immutable Phase-4 projection for a future RouterArchitect."""

    run_id: UUID
    reason: VerdictReason
    verifier_ref: str
    policy_digest: EvidenceHash
    plan_correlation: PlanCorrelation | None
    failed_task_ids: tuple[str, ...]
    stalled_task_ids: tuple[str, ...]
    remaining_provider_attempts: int
    remaining_node_attempts: int
    remaining_graph_cycles: int
    remaining_side_effect_attempts: int
    remaining_input_tokens: int
    remaining_output_tokens: int
    remaining_cost_micros: int
    remaining_wall_time_ms: int
    fault_refs: tuple[FaultRef, ...]
    effect_receipt_refs: tuple[EffectReceiptRef, ...]
    progress_hashes: tuple[EvidenceHash, ...]
    stagnation_hashes: tuple[EvidenceHash, ...]

    def __post_init__(self) -> None:
        validate_uuid(self.run_id, field_name="replan run_id")
        validate_canonical_identifier(self.verifier_ref, field_name="replan verifier_ref")
        for field_name, values in (
            ("failed_task_ids", self.failed_task_ids),
            ("stalled_task_ids", self.stalled_task_ids),
        ):
            if len(values) > MAX_EVIDENCE_REFS:
                raise ValueError(f"{field_name} exceeds bounded capacity")
            for value in values:
                validate_canonical_identifier(value, field_name=field_name)
        for value in (
            self.remaining_provider_attempts,
            self.remaining_node_attempts,
            self.remaining_graph_cycles,
            self.remaining_side_effect_attempts,
            self.remaining_input_tokens,
            self.remaining_output_tokens,
            self.remaining_cost_micros,
            self.remaining_wall_time_ms,
        ):
            validate_evidence_total(value, field_name="remaining control budget")


@dataclass(frozen=True, slots=True)
class RouterCensorVerdict:
    """One typed RouterCensor decision and its bounded terminal projection."""

    action: ControlAction
    reason: VerdictReason
    fault_refs: tuple[FaultRef, ...] = ()
    effect_receipt_refs: tuple[EffectReceiptRef, ...] = ()
    replan_request: ReplanRequest | None = None

    def __post_init__(self) -> None:
        if self.action not in _CONTROL_ACTIONS:
            raise ValueError("unsupported RouterCensor action")
        if self.action == "request_replan" and self.replan_request is None:
            raise ValueError("request_replan requires a ReplanRequest")
        if self.action != "request_replan" and self.replan_request is not None:
            raise ValueError("only request_replan may carry a ReplanRequest")


def _repeated_stagnation(snapshot: ControlEvidenceSnapshot, window: int) -> bool:
    if len(snapshot.stagnation_hashes) < window:
        return False
    recent = snapshot.stagnation_hashes[-window:]
    return len(set(recent)) == 1


def _elapsed_ms(snapshot: ControlEvidenceSnapshot) -> int:
    if not snapshot.chronos_decisions:
        return 0
    return snapshot.chronos_decisions[-1].elapsed_ms


def _remaining(limit: int, consumed: int) -> int:
    return max(0, limit - consumed)


class RouterCensor:
    """Evaluate one immutable evidence bundle without I/O or hidden defaults."""

    @staticmethod
    def _select_action(
        policy: GraphRunControlPolicy,
        preferred: ControlAction,
    ) -> ControlAction:
        if preferred in policy.allowed_actions:
            return preferred
        return "abort_hard"

    def _verdict(
        self,
        policy: GraphRunControlPolicy,
        evidence: ResolvedControlEvidence,
        *,
        action: ControlAction,
        reason: VerdictReason,
    ) -> RouterCensorVerdict:
        selected = self._select_action(policy, action)
        snapshot = evidence.snapshot
        fault_refs = tuple(item.fault_ref for item in evidence.faults)
        replan_request: ReplanRequest | None = None
        if selected == "request_replan":
            replan_request = ReplanRequest(
                run_id=evidence.run_id,
                reason=reason,
                verifier_ref=policy.verifier_ref,
                policy_digest=policy.policy_digest,
                plan_correlation=evidence.plan_correlation,
                failed_task_ids=evidence.failed_task_ids,
                stalled_task_ids=evidence.stalled_task_ids,
                remaining_provider_attempts=_remaining(
                    policy.max_provider_attempts, snapshot.model_attempts
                ),
                remaining_node_attempts=_remaining(
                    policy.max_node_attempts, snapshot.node_attempts
                ),
                remaining_graph_cycles=_remaining(policy.max_graph_cycles, snapshot.graph_cycles),
                remaining_side_effect_attempts=_remaining(
                    policy.max_side_effect_attempts, snapshot.tool_attempts
                ),
                remaining_input_tokens=_remaining(policy.max_input_tokens, snapshot.input_tokens),
                remaining_output_tokens=_remaining(
                    policy.max_output_tokens, snapshot.output_tokens
                ),
                remaining_cost_micros=_remaining(policy.max_cost_micros, snapshot.cost_micros),
                remaining_wall_time_ms=_remaining(
                    policy.max_wall_time_ms,
                    _elapsed_ms(snapshot),
                ),
                fault_refs=fault_refs,
                effect_receipt_refs=snapshot.effect_receipt_refs,
                progress_hashes=snapshot.progress_hashes,
                stagnation_hashes=snapshot.stagnation_hashes,
            )
        return RouterCensorVerdict(
            action=selected,
            reason=reason,
            fault_refs=fault_refs,
            effect_receipt_refs=snapshot.effect_receipt_refs,
            replan_request=replan_request,
        )

    def decide(
        self,
        policy: GraphRunControlPolicy,
        evidence: ResolvedControlEvidence,
    ) -> RouterCensorVerdict:
        """Return the highest-priority fail-closed decision for current evidence."""
        snapshot = evidence.snapshot
        if evidence.reference_integrity == "missing":
            return self._verdict(policy, evidence, action="abort_hard", reason="evidence_missing")
        if evidence.reference_integrity == "mismatch":
            return self._verdict(
                policy,
                evidence,
                action="abort_hard",
                reason="reference_integrity_mismatch",
            )
        if evidence.reference_integrity == "stale":
            return self._verdict(
                policy,
                evidence,
                action="abort_hard",
                reason="reference_integrity_stale",
            )

        stagnating = _repeated_stagnation(snapshot, policy.stagnation_window)
        effect_states = {receipt.effect_state for receipt in snapshot.effect_receipts}
        retryable_current_failure = bool(evidence.failed_task_ids) and any(
            item.retryable and item.current_attempt for item in evidence.faults
        )
        if "unknown" in effect_states:
            return self._verdict(
                policy,
                evidence,
                action="request_human_review",
                reason="effect_state_unknown",
            )
        if "committed" in effect_states and (stagnating or retryable_current_failure):
            return self._verdict(
                policy,
                evidence,
                action="request_human_review",
                reason="committed_effect_requires_review",
            )
        if "compensated" in effect_states and (stagnating or retryable_current_failure):
            return self._verdict(
                policy,
                evidence,
                action="abort_soft",
                reason="compensated_effect_requires_policy",
            )

        exhausted: tuple[tuple[bool, VerdictReason], ...] = (
            (
                snapshot.model_attempts >= policy.max_provider_attempts,
                "provider_attempt_budget_exhausted",
            ),
            (snapshot.node_attempts >= policy.max_node_attempts, "node_attempt_budget_exhausted"),
            (snapshot.graph_cycles >= policy.max_graph_cycles, "graph_cycle_budget_exhausted"),
            (
                snapshot.tool_attempts >= policy.max_side_effect_attempts,
                "side_effect_budget_exhausted",
            ),
            (snapshot.input_tokens >= policy.max_input_tokens, "input_token_budget_exhausted"),
            (snapshot.output_tokens >= policy.max_output_tokens, "output_token_budget_exhausted"),
            (snapshot.cost_micros >= policy.max_cost_micros, "cost_budget_exhausted"),
            (_elapsed_ms(snapshot) >= policy.max_wall_time_ms, "wall_time_budget_exhausted"),
        )
        for is_exhausted, reason in exhausted:
            if is_exhausted:
                return self._verdict(
                    policy,
                    evidence,
                    action="abort_soft",
                    reason=reason,
                )

        low_q = (
            bool(evidence.synapses)
            and min(item.q_composite for item in evidence.synapses) < policy.low_q_threshold
        )
        repeated_fault = any(item.recurrence_count > 1 for item in evidence.faults)
        if stagnating and low_q and repeated_fault:
            return self._verdict(
                policy,
                evidence,
                action="request_replan",
                reason="stagnation_low_q_repeated_fault",
            )

        if retryable_current_failure:
            replay_safe = not snapshot.effect_receipts or all(
                receipt.effect_state == "not_started" and receipt.replay_safe
                for receipt in snapshot.effect_receipts
            )
            if replay_safe:
                return self._verdict(
                    policy,
                    evidence,
                    action="retry",
                    reason="retryable_infra_fault",
                )
            return self._verdict(
                policy,
                evidence,
                action="request_human_review",
                reason="replay_unsafe_effect_requires_review",
            )

        if stagnating:
            return self._verdict(
                policy,
                evidence,
                action="abort_soft",
                reason="stagnation_detected",
            )

        if any(read.degraded for read in snapshot.brain_reads):
            return self._verdict(
                policy,
                evidence,
                action="degrade",
                reason="brain_read_degraded",
            )
        return self._verdict(
            policy,
            evidence,
            action="continue",
            reason="policy_continue",
        )


__all__ = [
    "CensorFaultEvidence",
    "ControlAction",
    "CoordinationSummary",
    "GraphRunControlPolicy",
    "ReferenceIntegrity",
    "ReplanRequest",
    "ResolvedControlEvidence",
    "RouterCensor",
    "RouterCensorVerdict",
    "SynapseQEvidence",
    "VerdictReason",
]

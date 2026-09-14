"""Immutable closed contracts for Router-owned runtime evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal
from uuid import UUID

from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence
from contextunity.core.sdk.execution_trace_artifacts import ExecutionTraceArtifactRef
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from contextunity.core.sdk.types import (
    BRAIN_READ_DEPTHS,
    BRAIN_READ_EVIDENCE_OUTCOMES,
    BRAIN_READ_KINDS,
    BrainReadDepth,
    BrainReadEvidenceOutcome,
    BrainReadKind,
    TraceControlAction,
    TraceControlReason,
)
from contextunity.core.search_cells import ScopePath, terminal_project_scope_path

from contextunity.router.modules.observability.evidence_validation import (
    MAX_EVIDENCE_REFS,
    MAX_EVIDENCE_TOTAL,
    MAX_EVIDENCE_VALUE_LENGTH,
    validate_canonical_identifier,
    validate_collection_members,
    validate_evidence_hash,
    validate_evidence_total,
    validate_uuid,
)
from contextunity.router.modules.observability.prompt_evidence import (
    MAX_REDACTED_PREVIEW_LENGTH,
    REDACTION_POLICY_VERSION,
    PromptEvidence,
    redact_prompt_preview,
)
from contextunity.router.modules.observability.tool_effects import ToolEffectReceipt


def _validate_guidance_evidence(value: object) -> None:
    if value is not None and not isinstance(value, AgenticGuidanceEvidence):
        raise ValueError("guidance evidence must be an AgenticGuidanceEvidence")


type ControlAction = TraceControlAction
type VerdictReason = TraceControlReason

_CONTROL_ACTIONS = frozenset(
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
_VERDICT_REASONS = frozenset(
    {
        "evidence_missing",
        "reference_integrity_mismatch",
        "reference_integrity_stale",
        "effect_state_unknown",
        "committed_effect_requires_review",
        "compensated_effect_requires_policy",
        "replay_unsafe_effect_requires_review",
        "provider_attempt_budget_exhausted",
        "node_attempt_budget_exhausted",
        "graph_cycle_budget_exhausted",
        "side_effect_budget_exhausted",
        "input_token_budget_exhausted",
        "output_token_budget_exhausted",
        "cost_budget_exhausted",
        "wall_time_budget_exhausted",
        "stagnation_low_q_repeated_fault",
        "stagnation_detected",
        "retryable_infra_fault",
        "brain_read_degraded",
        "policy_continue",
    }
)


type ChronosDecisionKind = Literal[
    "run_started",
    "schedule_eligible",
    "deadline_expired",
    "node_attempt_budget_exhausted",
    "graph_cycle_budget_exhausted",
]


class TerminalReason(StrEnum):
    """Closed raw-content-free reasons for terminal run finalization."""

    VERIFIED_SUCCESS = "verified_success"
    FAILED = "failed"
    BLOCKED = "blocked"
    BUDGET_EXHAUSTED = "budget_exhausted"
    CANCELLED = "cancelled"
    HUMAN_REVIEW_REQUIRED = "human_review_required"
    REPLAN_REQUESTED = "replan_requested"


def _validate_terminal_reason(value: object) -> None:
    if not isinstance(value, TerminalReason):
        raise ValueError("unsupported terminal reason")


def _validate_registration_hash(value: object) -> None:
    if value is not None and not isinstance(value, EvidenceHash):
        raise ValueError("registration_hash must be an EvidenceHash")


def _validate_plan_correlation(value: object) -> None:
    if value is not None and not isinstance(value, PlanCorrelation):
        raise ValueError("plan_correlation must be a PlanCorrelation")


def validate_terminal_outcome(*, terminal_status: object, terminal_reason: object) -> None:
    """Reject impossible terminal status/reason combinations."""
    _validate_terminal_reason(terminal_reason)
    consistent = (
        terminal_status == "succeeded"
        and terminal_reason is TerminalReason.VERIFIED_SUCCESS
        or terminal_status == "cancelled"
        and terminal_reason is TerminalReason.CANCELLED
        or terminal_status == "failed"
        and terminal_reason
        in (
            TerminalReason.FAILED,
            TerminalReason.BLOCKED,
            TerminalReason.BUDGET_EXHAUSTED,
            TerminalReason.HUMAN_REVIEW_REQUIRED,
            TerminalReason.REPLAN_REQUESTED,
        )
    )
    if not consistent:
        raise ValueError("terminal status and reason are inconsistent")


def _validate_terminal_components(
    identity: object,
    correlation: object,
    control_evidence: object,
) -> None:
    if not isinstance(identity, ExecutionIdentity):
        raise ValueError("terminal identity must be an ExecutionIdentity")
    if not isinstance(correlation, CorrelationContext):
        raise ValueError("terminal correlation must be a CorrelationContext")
    if not isinstance(control_evidence, ControlEvidenceSnapshot):
        raise ValueError("terminal evidence must be a ControlEvidenceSnapshot")


@dataclass(frozen=True, slots=True)
class EvidenceHash:
    """Validated SHA-256 evidence digest with no raw payload content."""

    value: str

    def __post_init__(self) -> None:
        """Reject values that are not canonical lowercase SHA-256 digests."""
        validate_evidence_hash(self.value)


@dataclass(frozen=True, slots=True)
class ContributionRef:
    """Opaque typed reference to one DAG contribution."""

    ref_id: UUID

    def __post_init__(self) -> None:
        """Reject non-UUID contribution references."""
        validate_uuid(self.ref_id, field_name="contribution_ref")


@dataclass(frozen=True, slots=True)
class FanInRef:
    """Opaque typed reference to one validated fan-in resolution."""

    ref_id: UUID

    def __post_init__(self) -> None:
        validate_uuid(self.ref_id, field_name="fan_in_ref")


@dataclass(frozen=True, slots=True)
class FaultRef:
    """UDB occurrence ref plus optional in-run case/attempt correlation."""

    ref_id: UUID
    case_ref_id: UUID | None = None
    attempt_id: UUID | None = None

    def __post_init__(self) -> None:
        """Keep the persisted identity occurrence-based and correlation typed."""
        validate_uuid(self.ref_id, field_name="fault_ref")
        if self.case_ref_id is not None:
            validate_uuid(self.case_ref_id, field_name="fault case_ref")
        if self.attempt_id is not None:
            validate_uuid(self.attempt_id, field_name="fault attempt_id")


@dataclass(frozen=True, slots=True)
class EffectReceiptRef:
    """Opaque typed reference to one tool-effect receipt."""

    ref_id: UUID

    def __post_init__(self) -> None:
        """Reject non-UUID effect-receipt references."""
        validate_uuid(self.ref_id, field_name="effect_receipt_ref")


@dataclass(frozen=True, slots=True)
class GraphCycle:
    """One distinct graph-cycle identity, separate from node attempts."""

    cycle_id: UUID
    sequence: int

    def __post_init__(self) -> None:
        validate_uuid(self.cycle_id, field_name="graph_cycle_id")
        validate_evidence_total(self.sequence, field_name="graph_cycle sequence")


@dataclass(frozen=True, slots=True)
class BrainReadEvidence:
    """One bounded raw-content-free Brain-read control outcome."""

    query_kind: BrainReadKind
    requested_depth: BrainReadDepth
    effective_depth: BrainReadDepth
    outcome: BrainReadEvidenceOutcome
    degraded: bool
    queue_wait_ms: int
    duration_ms: int
    retryable: bool
    fault_ref: FaultRef | None = None

    def __post_init__(self) -> None:
        if self.query_kind not in BRAIN_READ_KINDS:
            raise ValueError("unsupported Brain-read query kind")
        if (
            self.requested_depth not in BRAIN_READ_DEPTHS
            or self.effective_depth not in BRAIN_READ_DEPTHS
        ):
            raise ValueError("unsupported Brain-read depth")
        if self.outcome not in BRAIN_READ_EVIDENCE_OUTCOMES:
            raise ValueError("unsupported Brain-read outcome")
        validate_evidence_total(self.queue_wait_ms, field_name="Brain-read queue_wait_ms")
        validate_evidence_total(self.duration_ms, field_name="Brain-read duration_ms")
        negative = self.degraded or self.outcome in (
            "queue_full",
            "deadline_exceeded",
            "brain_unavailable",
        )
        if negative != (self.fault_ref is not None):
            raise ValueError("negative Brain-read outcomes require exactly one fault_ref")


@dataclass(frozen=True, slots=True)
class ChronosDecision:
    """Raw-content-free RouterChronos in-GraphRun control decision."""

    run_id: UUID
    sequence: int
    kind: ChronosDecisionKind
    elapsed_ms: int
    deadline_ms: int

    def __post_init__(self) -> None:
        validate_uuid(self.run_id, field_name="chronos run_id")
        validate_evidence_total(self.sequence, field_name="chronos decision sequence")
        if self.kind not in (
            "run_started",
            "schedule_eligible",
            "deadline_expired",
            "node_attempt_budget_exhausted",
            "graph_cycle_budget_exhausted",
        ):
            raise ValueError("unsupported RouterChronos decision kind")
        validate_evidence_total(self.elapsed_ms, field_name="chronos elapsed_ms")
        validate_evidence_total(self.deadline_ms, field_name="chronos deadline_ms")
        if self.kind == "deadline_expired" and self.elapsed_ms < self.deadline_ms:
            raise ValueError("deadline decision precedes resolved deadline")


@dataclass(frozen=True, slots=True)
class PlanCorrelation:
    """Optional immutable plan/replan lineage attached to one GraphRun."""

    plan_id: str
    revision: int
    parent_plan_id: str | None = None
    parent_revision: int | None = None
    replan_ref: UUID | None = None

    def __post_init__(self) -> None:
        validate_canonical_identifier(self.plan_id, field_name="plan_id")
        validate_evidence_total(self.revision, field_name="plan revision")
        if self.parent_plan_id is None:
            if self.parent_revision is not None or self.replan_ref is not None:
                raise ValueError("parent plan lineage requires a parent_plan_id")
            return
        validate_canonical_identifier(self.parent_plan_id, field_name="parent_plan_id")
        if self.parent_revision is None:
            raise ValueError("parent plan lineage requires a parent_revision")
        validate_evidence_total(self.parent_revision, field_name="parent plan revision")
        if self.replan_ref is None:
            raise ValueError("parent plan lineage requires a replan_ref")
        validate_uuid(self.replan_ref, field_name="replan_ref")


@dataclass(frozen=True, slots=True)
class ExecutionIdentity:
    """Router-resolved immutable authority and identity for one secured run."""

    tenant_id: str
    principal_id: str
    project_id: str
    graph_id: str
    run_id: UUID
    trace_id: UUID
    registration_hash: EvidenceHash | None = None
    plan_correlation: PlanCorrelation | None = None
    source_scope_path: ScopePath = field(init=False)

    def __post_init__(self) -> None:
        """Reject malformed identity fields and correlation ids."""
        validate_canonical_identifier(self.tenant_id, field_name="tenant_id")
        validate_canonical_identifier(self.principal_id, field_name="principal_id")
        validate_canonical_identifier(self.project_id, field_name="project_id")
        validate_canonical_identifier(self.graph_id, field_name="graph_id")
        validate_uuid(self.run_id, field_name="run_id")
        validate_uuid(self.trace_id, field_name="trace_id")
        _validate_registration_hash(self.registration_hash)
        _validate_plan_correlation(self.plan_correlation)
        object.__setattr__(
            self,
            "source_scope_path",
            terminal_project_scope_path(
                tenant_id=self.tenant_id,
                project_id=self.project_id,
            ),
        )


@dataclass(frozen=True, slots=True)
class CorrelationContext:
    """Bounded run and trace references propagated to runtime adapters."""

    run_id: UUID
    trace_id: UUID

    def __post_init__(self) -> None:
        """Reject malformed correlation ids."""
        validate_uuid(self.run_id, field_name="run_id")
        validate_uuid(self.trace_id, field_name="trace_id")


@dataclass(frozen=True, slots=True)
class ReplanRequestEvidence:
    """Bounded raw-content-free replan projection persisted on a control step."""

    run_id: UUID
    reason: VerdictReason
    verifier_ref: str
    policy_digest: EvidenceHash
    plan_correlation: PlanCorrelation | None = None
    failed_task_ids: tuple[str, ...] = ()
    stalled_task_ids: tuple[str, ...] = ()
    remaining_provider_attempts: int = 0
    remaining_node_attempts: int = 0
    remaining_graph_cycles: int = 0
    remaining_side_effect_attempts: int = 0
    remaining_input_tokens: int = 0
    remaining_output_tokens: int = 0
    remaining_cost_micros: int = 0
    remaining_wall_time_ms: int = 0
    fault_refs: tuple[FaultRef, ...] = ()
    effect_receipt_refs: tuple[EffectReceiptRef, ...] = ()
    progress_hashes: tuple[EvidenceHash, ...] = ()
    stagnation_hashes: tuple[EvidenceHash, ...] = ()

    def __post_init__(self) -> None:
        validate_uuid(self.run_id, field_name="replan run_id")
        if self.reason not in _VERDICT_REASONS:
            raise ValueError("replan request requires a closed reason")
        validate_canonical_identifier(self.verifier_ref, field_name="replan verifier_ref")
        _validate_plan_correlation(self.plan_correlation)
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
        for field_name, values in (
            ("failed_task_ids", self.failed_task_ids),
            ("stalled_task_ids", self.stalled_task_ids),
        ):
            if len(values) > MAX_EVIDENCE_REFS:
                raise ValueError(f"{field_name} exceeds bounded capacity")
            for value in values:
                validate_canonical_identifier(value, field_name=field_name)
        validate_collection_members(self.fault_refs, FaultRef, field_name="replan fault_refs")
        validate_collection_members(
            self.effect_receipt_refs,
            EffectReceiptRef,
            field_name="replan effect_receipt_refs",
        )
        validate_collection_members(
            self.progress_hashes,
            EvidenceHash,
            field_name="replan progress_hashes",
        )
        validate_collection_members(
            self.stagnation_hashes,
            EvidenceHash,
            field_name="replan stagnation_hashes",
        )


@dataclass(frozen=True, slots=True)
class NormalizedUsage:
    """Router-normalized accounting that storage and Forge must not recompute."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost_micros: int = 0
    provider_details: ProviderUsageDetails | None = None

    def __post_init__(self) -> None:
        """Reject negative, boolean, non-integral, or unbounded accounting."""
        validate_evidence_total(self.input_tokens, field_name="input_tokens")
        validate_evidence_total(self.output_tokens, field_name="output_tokens")
        validate_evidence_total(self.cost_micros, field_name="cost_micros")
        if (
            self.provider_details is not None
            and type(self.provider_details) is not ProviderUsageDetails
        ):
            raise ValueError("provider_details must be ProviderUsageDetails")


@dataclass(frozen=True, slots=True)
class TraceStep:
    """Closed ordered attempt projection with optional parent nesting."""

    sequence: int
    attempt_id: UUID
    kind: Literal["node", "model", "tool", "control"]
    name: str
    status: Literal["succeeded", "failed", "cancelled"]
    duration_ms: int
    usage: NormalizedUsage = NormalizedUsage()
    invocation_id: UUID | None = None
    parent_attempt_id: UUID | None = None
    prompt_evidence: PromptEvidence | None = None
    guidance_evidence: AgenticGuidanceEvidence | None = None
    artifact_ref: ExecutionTraceArtifactRef | None = None
    error_code: str | None = None
    control_action: ControlAction | None = None
    control_reason: VerdictReason | None = None
    evidence_refs: tuple[str, ...] = ()
    replan_request: ReplanRequestEvidence | None = None

    def __post_init__(self) -> None:
        """Reject unordered, malformed, or content-bearing step fields."""
        validate_evidence_total(self.sequence, field_name="step sequence")
        validate_uuid(self.attempt_id, field_name="attempt_id")
        if self.invocation_id is not None:
            validate_uuid(self.invocation_id, field_name="invocation_id")
        if self.parent_attempt_id is not None:
            validate_uuid(self.parent_attempt_id, field_name="parent_attempt_id")
            if self.parent_attempt_id == self.attempt_id:
                raise ValueError("trace step cannot parent itself")
        if self.kind not in ("node", "model", "tool", "control"):
            raise ValueError("unsupported trace step kind")
        validate_canonical_identifier(self.name, field_name="step name")
        if self.status not in ("succeeded", "failed", "cancelled"):
            raise ValueError("unsupported trace step status")
        validate_evidence_total(self.duration_ms, field_name="duration_ms")
        _validate_guidance_evidence(self.guidance_evidence)
        if self.kind != "model" and self.artifact_ref is not None:
            raise ValueError("protected artifact refs are allowed only on model steps")
        if self.artifact_ref is not None:
            if self.artifact_ref.identity.provider_attempt_id != self.attempt_id:
                raise ValueError("protected artifact ref does not match model attempt")
            if self.invocation_id != self.artifact_ref.identity.invocation_id:
                raise ValueError("protected artifact ref does not match model invocation")
        if self.error_code is not None:
            validate_canonical_identifier(self.error_code, field_name="step error_code")
            if self.status == "succeeded":
                raise ValueError("successful trace step cannot carry an error code")
        if len(self.evidence_refs) > MAX_EVIDENCE_REFS:
            raise ValueError("control step evidence refs exceed bounded capacity")
        for ref in self.evidence_refs:
            validate_canonical_identifier(ref, field_name="control evidence_ref")
        if self.kind == "control":
            if self.control_action not in _CONTROL_ACTIONS:
                raise ValueError("control step requires a closed action")
            if self.control_reason not in _VERDICT_REASONS:
                raise ValueError("control step requires a closed reason")
            if not self.evidence_refs:
                raise ValueError("control step requires closed evidence refs")
            if (self.control_action == "request_replan") != (self.replan_request is not None):
                raise ValueError("request_replan action requires exactly one replan request")
            if (
                self.replan_request is not None
                and self.replan_request.reason != self.control_reason
            ):
                raise ValueError("replan request reason does not match control reason")
        elif (
            self.control_action is not None
            or self.control_reason is not None
            or self.evidence_refs
            or self.replan_request is not None
        ):
            raise ValueError("control fields are allowed only on control steps")


@dataclass(frozen=True, slots=True)
class ControlEvidenceSnapshot:
    """Immutable raw-content-free projection for in-run control decisions."""

    node_attempts: int
    active_node_attempts: int
    failed_node_attempts: int
    model_attempts: int
    active_model_attempts: int
    failed_model_attempts: int
    tool_attempts: int
    active_tool_attempts: int
    failed_tool_attempts: int
    graph_cycles: int
    input_tokens: int
    output_tokens: int
    cost_micros: int
    progress_hashes: tuple[EvidenceHash, ...]
    stagnation_hashes: tuple[EvidenceHash, ...]
    contribution_refs: tuple[ContributionRef, ...]
    invalid_contribution_refs: tuple[ContributionRef, ...]
    fault_refs: tuple[FaultRef, ...]
    effect_receipt_refs: tuple[EffectReceiptRef, ...]
    effect_receipts: tuple[ToolEffectReceipt, ...] = ()
    graph_cycle_refs: tuple[GraphCycle, ...] = ()
    chronos_decisions: tuple[ChronosDecision, ...] = ()
    fan_in_refs: tuple[FanInRef, ...] = ()
    brain_reads: tuple[BrainReadEvidence, ...] = ()

    def __post_init__(self) -> None:
        """Reject unbounded counters and reference collections."""
        totals = (
            self.node_attempts,
            self.active_node_attempts,
            self.failed_node_attempts,
            self.model_attempts,
            self.active_model_attempts,
            self.failed_model_attempts,
            self.tool_attempts,
            self.active_tool_attempts,
            self.failed_tool_attempts,
            self.graph_cycles,
            self.input_tokens,
            self.output_tokens,
            self.cost_micros,
        )
        for value in totals:
            validate_evidence_total(value, field_name="control evidence total")
        attempt_groups = (
            (self.node_attempts, self.active_node_attempts, self.failed_node_attempts),
            (self.model_attempts, self.active_model_attempts, self.failed_model_attempts),
            (self.tool_attempts, self.active_tool_attempts, self.failed_tool_attempts),
        )
        for total, active, failed in attempt_groups:
            if active > total or failed > total or active + failed > total:
                raise ValueError("active and failed attempts cannot exceed total attempts")
        collections = (
            self.progress_hashes,
            self.stagnation_hashes,
            self.contribution_refs,
            self.invalid_contribution_refs,
            self.fault_refs,
            self.effect_receipt_refs,
            self.effect_receipts,
            self.graph_cycle_refs,
            self.chronos_decisions,
            self.fan_in_refs,
            self.brain_reads,
        )
        for values in collections:
            if len(values) > MAX_EVIDENCE_REFS:
                raise ValueError(f"control evidence refs exceed {MAX_EVIDENCE_REFS} entries")
        validate_collection_members(
            self.progress_hashes,
            EvidenceHash,
            field_name="progress_hashes",
        )
        validate_collection_members(
            self.stagnation_hashes,
            EvidenceHash,
            field_name="stagnation_hashes",
        )
        validate_collection_members(
            self.contribution_refs,
            ContributionRef,
            field_name="contribution_refs",
        )
        validate_collection_members(
            self.invalid_contribution_refs,
            ContributionRef,
            field_name="invalid_contribution_refs",
        )
        validate_collection_members(self.fault_refs, FaultRef, field_name="fault_refs")
        validate_collection_members(
            self.effect_receipt_refs,
            EffectReceiptRef,
            field_name="effect_receipt_refs",
        )
        validate_collection_members(
            self.effect_receipts,
            ToolEffectReceipt,
            field_name="effect_receipts",
        )
        validate_collection_members(
            self.graph_cycle_refs,
            GraphCycle,
            field_name="graph_cycle_refs",
        )
        validate_collection_members(
            self.chronos_decisions,
            ChronosDecision,
            field_name="chronos_decisions",
        )
        validate_collection_members(self.fan_in_refs, FanInRef, field_name="fan_in_refs")
        validate_collection_members(
            self.brain_reads,
            BrainReadEvidence,
            field_name="brain_reads",
        )
        known_fault_refs = frozenset(self.fault_refs)
        if any(
            evidence.fault_ref is not None and evidence.fault_ref not in known_fault_refs
            for evidence in self.brain_reads
        ):
            raise ValueError("Brain-read fault_ref must be present in control fault_refs")
        cycle_ids = tuple(cycle.cycle_id for cycle in self.graph_cycle_refs)
        if len(cycle_ids) != len(set(cycle_ids)):
            raise ValueError("graph cycle identities must be unique")
        decision_ids = tuple(
            (decision.run_id, decision.sequence) for decision in self.chronos_decisions
        )
        if len(decision_ids) != len(set(decision_ids)):
            raise ValueError("RouterChronos decisions must have unique sequences")
        fan_in_ids = tuple(ref.ref_id for ref in self.fan_in_refs)
        if len(fan_in_ids) != len(set(fan_in_ids)):
            raise ValueError("fan-in references must be unique")


@dataclass(frozen=True, slots=True)
class FinalVerdict:
    """Closed terminal decision evidence; never a Q-mutation instruction."""

    verdict_digest: EvidenceHash
    terminal_status: Literal["succeeded", "failed", "cancelled"]
    terminal_reason: TerminalReason
    verifier_ref: str
    verifier_evidence_refs: tuple[str, ...]
    fault_class: str | None
    attribution_candidates: tuple[UUID, ...]
    node_attempts: int
    model_attempts: int
    tool_attempts: int
    input_tokens: int
    output_tokens: int
    cost_micros: int
    duration_ms: int

    def __post_init__(self) -> None:
        validate_terminal_outcome(
            terminal_status=self.terminal_status,
            terminal_reason=self.terminal_reason,
        )
        validate_canonical_identifier(self.verifier_ref, field_name="final verifier_ref")
        if not self.verifier_evidence_refs:
            raise ValueError("FinalVerdict requires verifier evidence")
        for ref in self.verifier_evidence_refs:
            validate_canonical_identifier(ref, field_name="final verifier evidence ref")
        if len(self.attribution_candidates) > MAX_EVIDENCE_REFS:
            raise ValueError("FinalVerdict attribution candidates exceed bounded capacity")
        if len(self.attribution_candidates) != len(set(self.attribution_candidates)):
            raise ValueError("FinalVerdict attribution candidates must be unique")
        for candidate in self.attribution_candidates:
            validate_uuid(candidate, field_name="FinalVerdict attribution candidate")
        for value in (
            self.node_attempts,
            self.model_attempts,
            self.tool_attempts,
            self.input_tokens,
            self.output_tokens,
            self.cost_micros,
            self.duration_ms,
        ):
            validate_evidence_total(value, field_name="FinalVerdict total")


@dataclass(frozen=True, slots=True)
class TerminalTraceSnapshot:
    """Exactly-once immutable terminal projection of one run recorder."""

    identity: ExecutionIdentity
    correlation: CorrelationContext
    control_evidence: ControlEvidenceSnapshot
    terminal_status: Literal["succeeded", "failed", "cancelled"]
    terminal_reason: TerminalReason
    steps: tuple[TraceStep, ...] = ()
    usage: NormalizedUsage = NormalizedUsage()
    duration_ms: int = 0
    prompt_evidence: tuple[PromptEvidence, ...] = ()
    provenance: tuple[str, ...] = ()
    security_flags: tuple[str, ...] = ()
    final_verdict: FinalVerdict | None = None

    def __post_init__(self) -> None:
        """Reject malformed status and raw or missing terminal reasons."""
        _validate_terminal_components(
            self.identity,
            self.correlation,
            self.control_evidence,
        )
        if self.terminal_status not in ("succeeded", "failed", "cancelled"):
            raise ValueError("unsupported terminal status")
        validate_terminal_outcome(
            terminal_status=self.terminal_status,
            terminal_reason=self.terminal_reason,
        )
        if (
            self.correlation.run_id != self.identity.run_id
            or self.correlation.trace_id != self.identity.trace_id
        ):
            raise ValueError("terminal correlation does not match execution identity")
        validate_evidence_total(self.duration_ms, field_name="duration_ms")
        validate_collection_members(self.steps, TraceStep, field_name="steps")
        validate_collection_members(
            self.prompt_evidence,
            PromptEvidence,
            field_name="prompt_evidence",
        )
        if tuple(step.sequence for step in self.steps) != tuple(range(len(self.steps))):
            raise ValueError("trace steps must have contiguous canonical order")
        step_ids = {step.attempt_id for step in self.steps}
        for step in self.steps:
            if step.parent_attempt_id is not None and step.parent_attempt_id not in step_ids:
                raise ValueError("trace step parent is missing")
        if (
            self.usage.input_tokens != self.control_evidence.input_tokens
            or self.usage.output_tokens != self.control_evidence.output_tokens
            or self.usage.cost_micros != self.control_evidence.cost_micros
        ):
            raise ValueError("terminal usage does not match recorder totals")
        for value in (*self.provenance, *self.security_flags):
            validate_canonical_identifier(value, field_name="terminal evidence code")


__all__ = [
    "ChronosDecision",
    "ChronosDecisionKind",
    "ContributionRef",
    "ControlAction",
    "ControlEvidenceSnapshot",
    "BrainReadDepth",
    "BrainReadEvidence",
    "BrainReadKind",
    "BrainReadEvidenceOutcome",
    "CorrelationContext",
    "EffectReceiptRef",
    "EvidenceHash",
    "ExecutionIdentity",
    "FanInRef",
    "FinalVerdict",
    "FaultRef",
    "GraphCycle",
    "MAX_EVIDENCE_REFS",
    "MAX_EVIDENCE_TOTAL",
    "MAX_EVIDENCE_VALUE_LENGTH",
    "MAX_REDACTED_PREVIEW_LENGTH",
    "NormalizedUsage",
    "PlanCorrelation",
    "PromptEvidence",
    "REDACTION_POLICY_VERSION",
    "ReplanRequestEvidence",
    "TerminalReason",
    "TerminalTraceSnapshot",
    "TraceStep",
    "VerdictReason",
    "redact_prompt_preview",
    "validate_terminal_outcome",
]

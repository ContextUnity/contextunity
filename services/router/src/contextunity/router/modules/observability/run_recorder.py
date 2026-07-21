"""Named Router run-recorder port and bounded in-memory implementation."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Literal
from uuid import UUID, uuid4

from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence
from contextunity.core.sdk.execution_trace_artifacts import ExecutionTraceArtifactRef
from contextunity.core.sdk.provider_usage import ProviderUsageDetails

from contextunity.router.modules.observability.run_evidence import (
    MAX_EVIDENCE_REFS,
    BrainReadEvidence,
    ChronosDecision,
    ContributionRef,
    ControlAction,
    ControlEvidenceSnapshot,
    CorrelationContext,
    EffectReceiptRef,
    EvidenceHash,
    ExecutionIdentity,
    FanInRef,
    FaultRef,
    GraphCycle,
    NormalizedUsage,
    ReplanRequestEvidence,
    TerminalTraceSnapshot,
    TraceStep,
    VerdictReason,
    validate_canonical_identifier,
    validate_evidence_total,
)
from contextunity.router.modules.observability.run_recorder_finalization import (
    RunRecorderFinalizationMixin,
)
from contextunity.router.modules.observability.run_recorder_port import (
    AttemptStatus,
    RunRecorder,
)
from contextunity.router.modules.observability.run_recorder_state import (
    AttemptState,
    require_bool,
    require_contribution_ref,
    require_effect_ref,
    require_fault_ref,
    require_hash,
    require_uuid,
    validate_status,
)
from contextunity.router.modules.observability.tool_effects import ToolEffectReceipt

MAX_RUN_ATTEMPTS = 4096
"""Maximum distinct node/model/tool attempts retained by one recorder."""


def _require_tool_effect_receipt(value: object) -> ToolEffectReceipt:
    if not isinstance(value, ToolEffectReceipt):
        raise ValueError("tool receipt must be a ToolEffectReceipt")
    return value


def _require_guidance_evidence(
    value: object,
) -> AgenticGuidanceEvidence | None:
    if value is not None and not isinstance(value, AgenticGuidanceEvidence):
        raise ValueError("guidance evidence must be an AgenticGuidanceEvidence")
    return value


class InMemoryRunRecorder(RunRecorderFinalizationMixin):
    """Thread-safe bounded evidence owner for one secured Router run."""

    def __init__(
        self,
        identity: ExecutionIdentity,
        correlation: CorrelationContext,
    ) -> None:
        if correlation.run_id != identity.run_id or correlation.trace_id != identity.trace_id:
            raise ValueError("correlation does not match execution identity")
        self._identity = identity
        self._correlation = correlation
        self._lock = threading.Lock()
        self._known_attempts: set[UUID] = set()
        self._attempts: list[AttemptState] = []
        self._attempt_by_id: dict[UUID, AttemptState] = {}
        self._active_nodes: set[UUID] = set()
        self._active_models: set[UUID] = set()
        self._active_tools: set[UUID] = set()
        self._node_attempts = 0
        self._failed_node_attempts = 0
        self._model_attempts = 0
        self._failed_model_attempts = 0
        self._tool_attempts = 0
        self._failed_tool_attempts = 0
        self._graph_cycles = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._cost_micros = 0
        self._progress_hashes: list[EvidenceHash] = []
        self._stagnation_hashes: list[EvidenceHash] = []
        self._contribution_refs: list[ContributionRef] = []
        self._invalid_contribution_refs: list[ContributionRef] = []
        self._fault_refs: list[FaultRef] = []
        self._effect_receipt_refs: list[EffectReceiptRef] = []
        self._effect_receipts: list[ToolEffectReceipt] = []
        self._reserved_tool_receipt_operations: set[UUID] = set()
        self._graph_cycle_refs: list[GraphCycle] = []
        self._chronos_decisions: list[ChronosDecision] = []
        self._fan_in_refs: list[FanInRef] = []
        self._brain_reads: list[BrainReadEvidence] = []
        self._terminal_snapshot: TerminalTraceSnapshot | None = None

    def _ensure_open_locked(self) -> None:
        if self._terminal_snapshot is not None:
            raise RuntimeError("run recorder is already closed")

    def _start_locked(
        self,
        attempt_id: UUID,
        active: set[UUID],
        *,
        kind: Literal["node", "model", "tool"],
        name: str,
        parent_attempt_id: UUID | None,
    ) -> None:
        self._ensure_open_locked()
        if attempt_id in self._known_attempts:
            raise ValueError("attempt id already exists")
        if len(self._known_attempts) >= MAX_RUN_ATTEMPTS:
            raise ValueError(f"run attempts exceed {MAX_RUN_ATTEMPTS} entries")
        self._known_attempts.add(attempt_id)
        active.add(attempt_id)
        attempt = AttemptState(
            attempt_id=attempt_id,
            kind=kind,
            name=name,
            parent_attempt_id=parent_attempt_id,
        )
        self._attempts.append(attempt)
        self._attempt_by_id[attempt_id] = attempt

    def _end_locked(
        self,
        attempt_id: UUID,
        active: set[UUID],
        *,
        status: AttemptStatus,
        duration_ms: int,
        usage: NormalizedUsage = NormalizedUsage(),
        error_code: str | None = None,
    ) -> None:
        self._ensure_open_locked()
        if attempt_id not in active:
            raise ValueError("attempt was not started or is already terminal")
        active.remove(attempt_id)
        attempt = self._attempt_by_id[attempt_id]
        attempt.status = status
        attempt.duration_ms = duration_ms
        attempt.usage = usage
        attempt.error_code = error_code

    @staticmethod
    def _ensure_capacity(values: Sequence[object], *, field_name: str) -> None:
        if len(values) >= MAX_EVIDENCE_REFS:
            raise ValueError(f"{field_name} exceeds {MAX_EVIDENCE_REFS} entries")

    def record_node_start(
        self,
        attempt_id: UUID,
        *,
        node_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        if parent_attempt_id is not None:
            parent_attempt_id = require_uuid(parent_attempt_id, field_name="parent_attempt_id")
        validate_canonical_identifier(node_name, field_name="node_name")
        with self._lock:
            new_total = validate_evidence_total(self._node_attempts + 1, field_name="node_attempts")
            self._start_locked(
                attempt_id,
                self._active_nodes,
                kind="node",
                name=node_name,
                parent_attempt_id=parent_attempt_id,
            )
            self._node_attempts = new_total

    def record_node_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        duration_ms: int = 0,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        validate_status(status, field_name="attempt status")
        with self._lock:
            self._end_locked(
                attempt_id,
                self._active_nodes,
                status=status,
                duration_ms=validate_evidence_total(duration_ms, field_name="duration_ms"),
            )
            if status != "succeeded":
                self._failed_node_attempts += 1

    def record_model_start(
        self,
        attempt_id: UUID,
        *,
        operation_name: str,
        parent_attempt_id: UUID | None = None,
        guidance_evidence: AgenticGuidanceEvidence | None = None,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        if parent_attempt_id is not None:
            parent_attempt_id = require_uuid(parent_attempt_id, field_name="parent_attempt_id")
        guidance_evidence = _require_guidance_evidence(guidance_evidence)
        validate_canonical_identifier(operation_name, field_name="operation_name")
        with self._lock:
            new_total = validate_evidence_total(
                self._model_attempts + 1, field_name="model_attempts"
            )
            self._start_locked(
                attempt_id,
                self._active_models,
                kind="model",
                name=operation_name,
                parent_attempt_id=parent_attempt_id,
            )
            self._attempt_by_id[attempt_id].guidance_evidence = guidance_evidence
            self._model_attempts = new_total

    def record_model_artifact(
        self,
        attempt_id: UUID,
        *,
        artifact_ref: ExecutionTraceArtifactRef,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        if artifact_ref.identity.provider_attempt_id != attempt_id:
            raise ValueError("protected artifact ref does not match model attempt")
        with self._lock:
            if attempt_id not in self._active_models:
                raise ValueError("model attempt is not active")
            attempt = self._attempt_by_id[attempt_id]
            if attempt.artifact_ref is not None and attempt.artifact_ref != artifact_ref:
                raise ValueError("model attempt already has a different artifact ref")
            attempt.artifact_ref = artifact_ref

    def record_model_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_micros: int = 0,
        duration_ms: int = 0,
        provider_details: ProviderUsageDetails | None = None,
        error_code: str | None = None,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        validate_status(status, field_name="attempt status")
        input_tokens = validate_evidence_total(input_tokens, field_name="input_tokens")
        output_tokens = validate_evidence_total(output_tokens, field_name="output_tokens")
        cost_micros = validate_evidence_total(cost_micros, field_name="cost_micros")
        if error_code is not None:
            validate_canonical_identifier(error_code, field_name="model error_code")
        with self._lock:
            new_input = validate_evidence_total(
                self._input_tokens + input_tokens, field_name="input_tokens"
            )
            new_output = validate_evidence_total(
                self._output_tokens + output_tokens, field_name="output_tokens"
            )
            new_cost = validate_evidence_total(
                self._cost_micros + cost_micros, field_name="cost_micros"
            )
            usage = NormalizedUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_micros=cost_micros,
                provider_details=provider_details,
            )
            self._end_locked(
                attempt_id,
                self._active_models,
                status=status,
                duration_ms=validate_evidence_total(duration_ms, field_name="duration_ms"),
                usage=usage,
                error_code=error_code,
            )
            self._input_tokens = new_input
            self._output_tokens = new_output
            self._cost_micros = new_cost
            if status != "succeeded":
                self._failed_model_attempts += 1

    def record_tool_start(
        self,
        attempt_id: UUID,
        *,
        tool_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        if parent_attempt_id is not None:
            parent_attempt_id = require_uuid(parent_attempt_id, field_name="parent_attempt_id")
        validate_canonical_identifier(tool_name, field_name="tool_name")
        with self._lock:
            new_total = validate_evidence_total(self._tool_attempts + 1, field_name="tool_attempts")
            self._start_locked(
                attempt_id,
                self._active_tools,
                kind="tool",
                name=tool_name,
                parent_attempt_id=parent_attempt_id,
            )
            self._tool_attempts = new_total

    def record_tool_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        effect_receipt_ref: EffectReceiptRef | None = None,
        duration_ms: int = 0,
    ) -> None:
        attempt_id = require_uuid(attempt_id, field_name="attempt_id")
        validate_status(status, field_name="attempt status")
        if effect_receipt_ref is not None:
            effect_receipt_ref = require_effect_ref(effect_receipt_ref)
        with self._lock:
            if effect_receipt_ref is not None:
                self._ensure_capacity(self._effect_receipt_refs, field_name="effect_receipt_refs")
            self._end_locked(
                attempt_id,
                self._active_tools,
                status=status,
                duration_ms=validate_evidence_total(duration_ms, field_name="duration_ms"),
            )
            if effect_receipt_ref is not None:
                self._effect_receipt_refs.append(effect_receipt_ref)
            if status != "succeeded":
                self._failed_tool_attempts += 1

    def record_graph_cycle(
        self,
        *,
        cycle_id: UUID | None = None,
        progress_hash: EvidenceHash | None = None,
        stagnation_hash: EvidenceHash | None = None,
    ) -> None:
        if progress_hash is not None:
            progress_hash = require_hash(progress_hash, field_name="progress_hash")
        if stagnation_hash is not None:
            stagnation_hash = require_hash(stagnation_hash, field_name="stagnation_hash")
        resolved_cycle_id = (
            uuid4() if cycle_id is None else require_uuid(cycle_id, field_name="graph_cycle_id")
        )
        with self._lock:
            self._ensure_open_locked()
            if resolved_cycle_id in self._known_attempts:
                raise ValueError("graph cycle identity cannot reuse an attempt identity")
            if any(cycle.cycle_id == resolved_cycle_id for cycle in self._graph_cycle_refs):
                raise ValueError("graph cycle id already exists")
            self._ensure_capacity(self._graph_cycle_refs, field_name="graph_cycle_refs")
            new_total = validate_evidence_total(self._graph_cycles + 1, field_name="graph_cycles")
            if progress_hash is not None:
                self._ensure_capacity(self._progress_hashes, field_name="progress_hashes")
            if stagnation_hash is not None:
                self._ensure_capacity(self._stagnation_hashes, field_name="stagnation_hashes")
            if progress_hash is not None:
                self._progress_hashes.append(progress_hash)
            if stagnation_hash is not None:
                self._stagnation_hashes.append(stagnation_hash)
            self._graph_cycle_refs.append(
                GraphCycle(cycle_id=resolved_cycle_id, sequence=self._graph_cycles)
            )
            self._graph_cycles = new_total

    def record_control_progress(
        self,
        *,
        progress_hash: EvidenceHash | None,
        stagnation_hash: EvidenceHash,
    ) -> None:
        """Append bounded progress hashes without inventing a graph cycle."""
        if progress_hash is not None:
            progress_hash = require_hash(progress_hash, field_name="progress_hash")
        stagnation_hash = require_hash(stagnation_hash, field_name="stagnation_hash")
        with self._lock:
            self._ensure_open_locked()
            if progress_hash is not None:
                self._ensure_capacity(self._progress_hashes, field_name="progress_hashes")
                self._progress_hashes.append(progress_hash)
                self._stagnation_hashes.clear()
                return
            self._ensure_capacity(self._stagnation_hashes, field_name="stagnation_hashes")
            self._stagnation_hashes.append(stagnation_hash)

    def record_control_verdict(
        self,
        verdict_id: UUID,
        *,
        action: ControlAction,
        reason: VerdictReason,
        evidence_refs: tuple[str, ...],
        replan_request: ReplanRequestEvidence | None = None,
    ) -> None:
        """Append one already-terminal RouterCensor step without a second recorder."""
        verdict_id = require_uuid(verdict_id, field_name="verdict_id")
        validated = TraceStep(
            sequence=0,
            attempt_id=verdict_id,
            kind="control",
            name="router_censor",
            status="succeeded",
            duration_ms=0,
            control_action=action,
            control_reason=reason,
            evidence_refs=evidence_refs,
            replan_request=replan_request,
        )
        with self._lock:
            self._ensure_open_locked()
            if verdict_id in self._known_attempts:
                raise ValueError("verdict id already exists")
            if len(self._known_attempts) >= MAX_RUN_ATTEMPTS:
                raise ValueError(f"run attempts exceed {MAX_RUN_ATTEMPTS} entries")
            self._known_attempts.add(verdict_id)
            self._attempts.append(
                AttemptState(
                    attempt_id=verdict_id,
                    kind="control",
                    name=validated.name,
                    parent_attempt_id=None,
                    status="succeeded",
                    control_action=validated.control_action,
                    control_reason=validated.control_reason,
                    evidence_refs=validated.evidence_refs,
                    replan_request=validated.replan_request,
                )
            )

    def record_chronos_decision(self, decision: ChronosDecision) -> None:
        """Record one ordered closed RouterChronos control decision."""
        with self._lock:
            self._ensure_open_locked()
            if decision.run_id != self._identity.run_id:
                raise ValueError("chronos decision run identity does not match recorder")
            self._ensure_capacity(self._chronos_decisions, field_name="chronos_decisions")
            if self._chronos_decisions:
                previous = self._chronos_decisions[-1]
                if decision.sequence != previous.sequence + 1:
                    raise ValueError("RouterChronos decision sequence is not contiguous")
            elif decision.sequence != 0:
                raise ValueError("RouterChronos decision sequence must start at zero")
            self._chronos_decisions.append(decision)

    def reserve_tool_receipt(self, *, operation_id: UUID) -> None:
        """Reserve bounded terminal-receipt capacity before an external effect."""
        operation_id = require_uuid(operation_id, field_name="tool operation_id")
        with self._lock:
            self._ensure_open_locked()
            if operation_id in self._reserved_tool_receipt_operations:
                raise ValueError("tool receipt operation is already reserved")
            if any(receipt.operation_id == operation_id for receipt in self._effect_receipts):
                raise ValueError("tool receipt operation is already recorded")
            if (
                len(self._effect_receipts) + len(self._reserved_tool_receipt_operations)
                >= MAX_EVIDENCE_REFS
            ):
                raise ValueError("effect_receipts exceeds bounded evidence capacity")
            self._reserved_tool_receipt_operations.add(operation_id)

    def release_tool_receipt_reservation(self, *, operation_id: UUID) -> None:
        """Release an unused reservation when invocation setup fails before a receipt."""
        operation_id = require_uuid(operation_id, field_name="tool operation_id")
        with self._lock:
            self._reserved_tool_receipt_operations.discard(operation_id)

    def record_tool_receipt(self, receipt: ToolEffectReceipt) -> None:
        """Retain one closed adapter receipt and consume its prior reservation."""
        receipt = _require_tool_effect_receipt(receipt)
        with self._lock:
            self._ensure_open_locked()
            for existing in self._effect_receipts:
                if existing.receipt_id == receipt.receipt_id:
                    if existing == receipt:
                        self._reserved_tool_receipt_operations.discard(receipt.operation_id)
                        return
                    raise ValueError("conflicting duplicate tool receipt id")
                if existing.idempotency_key == receipt.idempotency_key and existing != receipt:
                    raise ValueError("conflicting duplicate tool idempotency key")
            reserved = receipt.operation_id in self._reserved_tool_receipt_operations
            if not reserved:
                self._ensure_capacity(self._effect_receipts, field_name="effect_receipts")
            self._reserved_tool_receipt_operations.discard(receipt.operation_id)
            self._effect_receipts.append(receipt)
            self._effect_receipt_refs.append(EffectReceiptRef(receipt.receipt_id))

    def record_contribution(
        self,
        *,
        contribution_ref: ContributionRef,
        integrity_verified: bool,
    ) -> None:
        contribution_ref = require_contribution_ref(contribution_ref)
        integrity_verified = require_bool(integrity_verified, field_name="integrity_verified")
        with self._lock:
            self._ensure_open_locked()
            target = (
                self._contribution_refs if integrity_verified else self._invalid_contribution_refs
            )
            self._ensure_capacity(target, field_name="contribution_refs")
            target.append(contribution_ref)

    def record_brain_read(self, evidence: BrainReadEvidence) -> None:
        with self._lock:
            self._ensure_open_locked()
            self._ensure_capacity(self._brain_reads, field_name="brain_reads")
            self._brain_reads.append(evidence)

    def record_fan_in(self, *, fan_in_ref: FanInRef) -> None:
        """Record one validated fan-in resolution idempotently."""
        with self._lock:
            self._ensure_open_locked()
            if fan_in_ref in self._fan_in_refs:
                return
            self._ensure_capacity(self._fan_in_refs, field_name="fan_in_refs")
            self._fan_in_refs.append(fan_in_ref)

    def record_fault(self, *, fault_ref: FaultRef) -> None:
        fault_ref = require_fault_ref(fault_ref)
        with self._lock:
            self._ensure_open_locked()
            for index, existing in enumerate(self._fault_refs):
                if existing.ref_id != fault_ref.ref_id:
                    continue
                if existing == fault_ref:
                    continue
                self._fault_refs[index] = FaultRef(
                    ref_id=existing.ref_id,
                    case_ref_id=fault_ref.case_ref_id or existing.case_ref_id,
                    attempt_id=fault_ref.attempt_id or existing.attempt_id,
                )
                return
            self._ensure_capacity(self._fault_refs, field_name="fault_refs")
            self._fault_refs.append(fault_ref)

    def _snapshot_locked(self) -> ControlEvidenceSnapshot:
        return ControlEvidenceSnapshot(
            node_attempts=self._node_attempts,
            active_node_attempts=len(self._active_nodes),
            failed_node_attempts=self._failed_node_attempts,
            model_attempts=self._model_attempts,
            active_model_attempts=len(self._active_models),
            failed_model_attempts=self._failed_model_attempts,
            tool_attempts=self._tool_attempts,
            active_tool_attempts=len(self._active_tools),
            failed_tool_attempts=self._failed_tool_attempts,
            graph_cycles=self._graph_cycles,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            cost_micros=self._cost_micros,
            progress_hashes=tuple(self._progress_hashes),
            stagnation_hashes=tuple(self._stagnation_hashes),
            contribution_refs=tuple(self._contribution_refs),
            invalid_contribution_refs=tuple(self._invalid_contribution_refs),
            fault_refs=tuple(self._fault_refs),
            effect_receipt_refs=tuple(self._effect_receipt_refs),
            effect_receipts=tuple(self._effect_receipts),
            graph_cycle_refs=tuple(self._graph_cycle_refs),
            chronos_decisions=tuple(self._chronos_decisions),
            fan_in_refs=tuple(self._fan_in_refs),
            brain_reads=tuple(self._brain_reads),
        )

    def control_snapshot(self) -> ControlEvidenceSnapshot:
        with self._lock:
            return self._snapshot_locked()


__all__ = ["InMemoryRunRecorder", "MAX_RUN_ATTEMPTS", "RunRecorder"]

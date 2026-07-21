"""Typed direct RunRecorder surface exposed by the LangChain trace adapter."""

from __future__ import annotations

from uuid import UUID

from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence
from contextunity.core.sdk.execution_trace_artifacts import ExecutionTraceArtifactRef
from contextunity.core.sdk.provider_usage import ProviderUsageDetails

from contextunity.router.modules.observability.run_evidence import (
    BrainReadEvidence,
    ChronosDecision,
    ContributionRef,
    ControlAction,
    ControlEvidenceSnapshot,
    EffectReceiptRef,
    EvidenceHash,
    FanInRef,
    FaultRef,
    PromptEvidence,
    ReplanRequestEvidence,
    VerdictReason,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder
from contextunity.router.modules.observability.run_recorder_port import AttemptStatus
from contextunity.router.modules.observability.tool_effects import ToolEffectReceipt


class RuntimeRecorderPortMixin:
    """Forward direct runtime evidence writes to the sole mutable recorder."""

    _run_recorder: InMemoryRunRecorder
    _recorded_attempts: set[UUID]
    _system_prompt_evidence: dict[tuple[str, str], PromptEvidence]

    def control_snapshot(self) -> ControlEvidenceSnapshot:
        return self._run_recorder.control_snapshot()

    def record_node_start(
        self,
        attempt_id: UUID,
        *,
        node_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        self._run_recorder.record_node_start(
            attempt_id,
            node_name=node_name,
            parent_attempt_id=parent_attempt_id,
        )
        self._recorded_attempts.add(attempt_id)

    def record_node_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        duration_ms: int = 0,
    ) -> None:
        self._run_recorder.record_node_end(
            attempt_id,
            status=status,
            duration_ms=duration_ms,
        )

    def record_model_start(
        self,
        attempt_id: UUID,
        *,
        operation_name: str,
        parent_attempt_id: UUID | None = None,
        guidance_evidence: AgenticGuidanceEvidence | None = None,
    ) -> None:
        self._run_recorder.record_model_start(
            attempt_id,
            operation_name=operation_name,
            parent_attempt_id=parent_attempt_id,
            guidance_evidence=guidance_evidence,
        )
        self._recorded_attempts.add(attempt_id)

    def record_model_artifact(
        self,
        attempt_id: UUID,
        *,
        artifact_ref: ExecutionTraceArtifactRef,
    ) -> None:
        self._run_recorder.record_model_artifact(
            attempt_id,
            artifact_ref=artifact_ref,
        )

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
        self._run_recorder.record_model_end(
            attempt_id,
            status=status,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_micros=cost_micros,
            duration_ms=duration_ms,
            provider_details=provider_details,
            error_code=error_code,
        )

    def record_tool_start(
        self,
        attempt_id: UUID,
        *,
        tool_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        self._run_recorder.record_tool_start(
            attempt_id,
            tool_name=tool_name,
            parent_attempt_id=parent_attempt_id,
        )
        self._recorded_attempts.add(attempt_id)

    def record_tool_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        effect_receipt_ref: EffectReceiptRef | None = None,
        duration_ms: int = 0,
    ) -> None:
        self._run_recorder.record_tool_end(
            attempt_id,
            status=status,
            effect_receipt_ref=effect_receipt_ref,
            duration_ms=duration_ms,
        )

    def record_control_progress(
        self,
        *,
        progress_hash: EvidenceHash | None,
        stagnation_hash: EvidenceHash,
    ) -> None:
        self._run_recorder.record_control_progress(
            progress_hash=progress_hash,
            stagnation_hash=stagnation_hash,
        )

    def record_control_verdict(
        self,
        verdict_id: UUID,
        *,
        action: ControlAction,
        reason: VerdictReason,
        evidence_refs: tuple[str, ...],
        replan_request: ReplanRequestEvidence | None = None,
    ) -> None:
        self._run_recorder.record_control_verdict(
            verdict_id,
            action=action,
            reason=reason,
            evidence_refs=evidence_refs,
            replan_request=replan_request,
        )
        self._recorded_attempts.add(verdict_id)

    def record_chronos_decision(self, decision: ChronosDecision) -> None:
        self._run_recorder.record_chronos_decision(decision)

    def record_brain_read(self, evidence: BrainReadEvidence) -> None:
        self._run_recorder.record_brain_read(evidence)

    def reserve_tool_receipt(self, *, operation_id: UUID) -> None:
        self._run_recorder.reserve_tool_receipt(operation_id=operation_id)

    def release_tool_receipt_reservation(self, *, operation_id: UUID) -> None:
        self._run_recorder.release_tool_receipt_reservation(operation_id=operation_id)

    def record_tool_receipt(self, receipt: ToolEffectReceipt) -> None:
        self._run_recorder.record_tool_receipt(receipt)

    def record_graph_cycle(
        self,
        *,
        cycle_id: UUID | None = None,
        progress_hash: EvidenceHash | None = None,
        stagnation_hash: EvidenceHash | None = None,
    ) -> None:
        self._run_recorder.record_graph_cycle(
            cycle_id=cycle_id,
            progress_hash=progress_hash,
            stagnation_hash=stagnation_hash,
        )

    def record_contribution(
        self,
        *,
        contribution_ref: ContributionRef,
        integrity_verified: bool,
    ) -> None:
        self._run_recorder.record_contribution(
            contribution_ref=contribution_ref,
            integrity_verified=integrity_verified,
        )

    def record_fan_in(self, *, fan_in_ref: FanInRef) -> None:
        self._run_recorder.record_fan_in(fan_in_ref=fan_in_ref)

    def record_fault(self, *, fault_ref: FaultRef) -> None:
        self._run_recorder.record_fault(fault_ref=fault_ref)


__all__ = ["RuntimeRecorderPortMixin"]

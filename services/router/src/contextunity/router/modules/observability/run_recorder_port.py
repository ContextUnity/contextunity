"""Closed named application port for Router runtime evidence recording."""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable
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
    TerminalReason,
    TerminalTraceSnapshot,
    VerdictReason,
)
from contextunity.router.modules.observability.tool_effects import ToolEffectReceipt

type AttemptStatus = Literal["succeeded", "failed", "cancelled"]
type TerminalStatus = Literal["succeeded", "failed", "cancelled"]


@runtime_checkable
class RunRecorder(Protocol):
    """Bounded in-memory evidence port for one secured graph run.

    Callers open and close attempt records through this port. The terminal
    snapshot is produced once; Brain owns its durable persistence separately.
    """

    def record_node_start(
        self,
        attempt_id: UUID,
        *,
        node_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        """Open one uniquely identified node attempt."""
        ...

    def record_node_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        duration_ms: int = 0,
    ) -> None:
        """Terminalize one previously opened node attempt."""
        ...

    def record_model_start(
        self,
        attempt_id: UUID,
        *,
        operation_name: str,
        parent_attempt_id: UUID | None = None,
        guidance_evidence: AgenticGuidanceEvidence | None = None,
    ) -> None:
        """Open a model attempt with its already-resolved applicability evidence."""
        ...

    def record_model_artifact(
        self,
        attempt_id: UUID,
        *,
        artifact_ref: ExecutionTraceArtifactRef,
    ) -> None:
        """Attach one raw-content-free protected artifact ref to an active model attempt."""
        ...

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
        """Terminalize a model attempt with bounded normalized accounting."""
        ...

    def record_tool_start(
        self,
        attempt_id: UUID,
        *,
        tool_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        """Open one uniquely identified tool attempt."""
        ...

    def record_tool_end(
        self,
        attempt_id: UUID,
        *,
        status: AttemptStatus,
        effect_receipt_ref: EffectReceiptRef | None = None,
        duration_ms: int = 0,
    ) -> None:
        """Terminalize a tool attempt with an optional typed effect receipt."""
        ...

    def record_graph_cycle(
        self,
        *,
        cycle_id: UUID | None = None,
        progress_hash: EvidenceHash | None = None,
        stagnation_hash: EvidenceHash | None = None,
    ) -> None:
        """Record a graph cycle with raw-content-free progress evidence."""
        ...

    def record_control_progress(
        self,
        *,
        progress_hash: EvidenceHash | None,
        stagnation_hash: EvidenceHash,
    ) -> None:
        """Record verifier-owned progress and one action/evidence stagnation hash."""
        ...

    def record_control_verdict(
        self,
        verdict_id: UUID,
        *,
        action: ControlAction,
        reason: VerdictReason,
        evidence_refs: tuple[str, ...],
        replan_request: ReplanRequestEvidence | None = None,
    ) -> None:
        """Record one immutable raw-content-free RouterCensor trace step."""
        ...

    def record_chronos_decision(self, decision: ChronosDecision) -> None:
        """Record one closed RouterChronos control decision."""
        ...

    def record_brain_read(self, evidence: BrainReadEvidence) -> None:
        """Record one bounded Brain-read bulkhead/degradation outcome."""
        ...

    def reserve_tool_receipt(self, *, operation_id: UUID) -> None:
        """Reserve receipt capacity before an external operation begins.

        Args:
            operation_id: Identity of the operation expected to produce a
                terminal effect receipt.

        Raises:
            ValueError: If the operation is already reserved or recorded, or
                the bounded receipt capacity is exhausted.
            RuntimeError: If the recorder is already closed.
        """
        ...

    def release_tool_receipt_reservation(self, *, operation_id: UUID) -> None:
        """Release an unused receipt reservation after setup failure.

        Args:
            operation_id: Operation whose unused reservation is discarded.
        """
        ...

    def record_tool_receipt(self, receipt: ToolEffectReceipt) -> None:
        """Retain a closed tool-effect receipt and consume its reservation.

        An identical receipt ID replay is accepted; a conflicting receipt ID
        or idempotency key is rejected. An unreserved receipt may still be
        accepted while bounded capacity remains.

        Args:
            receipt: Adapter-owned terminal effect evidence.

        Raises:
            ValueError: If receipt identity conflicts or capacity is exhausted.
            RuntimeError: If the recorder is already closed.
        """
        ...

    def record_contribution(
        self,
        *,
        contribution_ref: ContributionRef,
        integrity_verified: bool,
    ) -> None:
        """Record a typed contribution reference and integrity outcome."""
        ...

    def record_fan_in(self, *, fan_in_ref: FanInRef) -> None:
        """Record one validated fan-in resolution."""
        ...

    def record_fault(self, *, fault_ref: FaultRef) -> None:
        """Record one typed fault occurrence reference."""
        ...

    def control_snapshot(self) -> ControlEvidenceSnapshot:
        """Return an immutable bounded snapshot without a Brain read."""
        ...

    def close(
        self,
        *,
        terminal_status: TerminalStatus,
        terminal_reason: TerminalReason,
        duration_ms: int = 0,
        prompt_evidence: tuple[PromptEvidence, ...] = (),
        provenance: tuple[str, ...] = (),
        security_flags: tuple[str, ...] = (),
    ) -> TerminalTraceSnapshot:
        """Return one immutable terminal snapshot for this run.

        A repeated close with the same terminal status and reason returns the
        original snapshot. A different terminal outcome conflicts. Successful
        closure requires all node, model, and tool attempts to be closed.

        Args:
            terminal_status: Closed success, failure, or cancellation status.
            terminal_reason: Typed reason compatible with the status.
            duration_ms: Bounded run duration in milliseconds.
            prompt_evidence: Bounded prompt references without raw prompt text.
            provenance: Bounded source provenance for the terminal record.
            security_flags: Bounded security decisions carried to the record.

        Returns:
            The original or newly built terminal trace snapshot.

        Raises:
            ValueError: If the terminal outcome is invalid or conflicts with a
                previous close.
            RuntimeError: If success is requested with active attempts.
        """
        ...


__all__ = ["AttemptStatus", "RunRecorder", "TerminalStatus"]

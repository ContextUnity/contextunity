"""Private validated attempt state for the in-memory run recorder."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence
from contextunity.core.sdk.execution_trace_artifacts import ExecutionTraceArtifactRef

from contextunity.router.modules.observability.run_evidence import (
    ContributionRef,
    ControlAction,
    ControlEvidenceSnapshot,
    CorrelationContext,
    EffectReceiptRef,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
    NormalizedUsage,
    PromptEvidence,
    ReplanRequestEvidence,
    TerminalReason,
    TerminalTraceSnapshot,
    TraceStep,
    VerdictReason,
)
from contextunity.router.modules.observability.run_recorder_port import (
    AttemptStatus,
    TerminalStatus,
)


@dataclass(slots=True)
class AttemptState:
    attempt_id: UUID
    kind: Literal["node", "model", "tool", "control"]
    name: str
    parent_attempt_id: UUID | None
    status: AttemptStatus | None = None
    duration_ms: int = 0
    usage: NormalizedUsage = NormalizedUsage()
    guidance_evidence: AgenticGuidanceEvidence | None = None
    artifact_ref: ExecutionTraceArtifactRef | None = None
    error_code: str | None = None
    control_action: ControlAction | None = None
    control_reason: VerdictReason | None = None
    evidence_refs: tuple[str, ...] = ()
    replan_request: ReplanRequestEvidence | None = None


def validate_status(value: object, *, field_name: str) -> None:
    if value not in ("succeeded", "failed", "cancelled"):
        raise ValueError(f"unsupported {field_name}")


def require_uuid(value: object, *, field_name: str) -> UUID:
    if not isinstance(value, UUID):
        raise ValueError(f"{field_name} must be a UUID")
    if value.int == 0:
        raise ValueError(f"{field_name} must not be the nil UUID")
    return value


def require_hash(value: object, *, field_name: str) -> EvidenceHash:
    if not isinstance(value, EvidenceHash):
        raise ValueError(f"{field_name} must be an EvidenceHash")
    return value


def require_contribution_ref(value: object) -> ContributionRef:
    if not isinstance(value, ContributionRef):
        raise ValueError("contribution_ref must be a ContributionRef")
    return value


def require_fault_ref(value: object) -> FaultRef:
    if not isinstance(value, FaultRef):
        raise ValueError("fault_ref must be a FaultRef")
    return value


def require_effect_ref(value: object) -> EffectReceiptRef:
    if not isinstance(value, EffectReceiptRef):
        raise ValueError("effect_receipt_ref must be an EffectReceiptRef")
    return value


def require_bool(value: object, *, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field_name} must be a boolean")
    return value


def require_terminal_reason(value: object) -> TerminalReason:
    if not isinstance(value, TerminalReason):
        raise ValueError("unsupported terminal reason")
    return value


def build_terminal_snapshot(
    *,
    identity: ExecutionIdentity,
    correlation: CorrelationContext,
    attempts: Sequence[AttemptState],
    control: ControlEvidenceSnapshot,
    terminal_status: TerminalStatus,
    terminal_reason: TerminalReason,
    duration_ms: int,
    prompt_evidence: tuple[PromptEvidence, ...],
    provenance: tuple[str, ...],
    security_flags: tuple[str, ...],
) -> TerminalTraceSnapshot:
    """Project immutable terminal data after the recorder lock is closed."""
    steps = tuple(
        TraceStep(
            sequence=sequence,
            attempt_id=attempt.attempt_id,
            kind=attempt.kind,
            name=attempt.name,
            status=attempt.status or terminal_status,
            duration_ms=attempt.duration_ms,
            usage=attempt.usage,
            invocation_id=(
                attempt.artifact_ref.identity.invocation_id
                if attempt.artifact_ref is not None
                else None
            ),
            parent_attempt_id=attempt.parent_attempt_id,
            guidance_evidence=attempt.guidance_evidence,
            artifact_ref=attempt.artifact_ref,
            error_code=attempt.error_code,
            control_action=attempt.control_action,
            control_reason=attempt.control_reason,
            evidence_refs=attempt.evidence_refs,
            replan_request=attempt.replan_request,
        )
        for sequence, attempt in enumerate(attempts)
    )
    return TerminalTraceSnapshot(
        identity=identity,
        correlation=correlation,
        control_evidence=control,
        terminal_status=terminal_status,
        terminal_reason=terminal_reason,
        steps=steps,
        usage=NormalizedUsage(
            input_tokens=control.input_tokens,
            output_tokens=control.output_tokens,
            cost_micros=control.cost_micros,
        ),
        duration_ms=duration_ms,
        prompt_evidence=prompt_evidence,
        provenance=provenance,
        security_flags=security_flags,
    )


__all__ = [
    "AttemptState",
    "build_terminal_snapshot",
    "require_bool",
    "require_contribution_ref",
    "require_effect_ref",
    "require_fault_ref",
    "require_hash",
    "require_terminal_reason",
    "require_uuid",
    "validate_status",
]

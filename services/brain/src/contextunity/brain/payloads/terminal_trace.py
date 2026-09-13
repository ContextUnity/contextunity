"""Terminal execution-trace ingress payload and durable identity validation."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from contextunity.core.sdk.types import BrainReadEvidenceWire, StrictPayloadModel
from contextunity.core.types import JsonDict, is_object_dict, is_object_list
from pydantic import Field, model_validator

from .terminal_trace_control import FinalVerdictPayload, TraceControlEvidencePayload
from .terminal_trace_steps import (
    PromptEvidencePayload,
    TraceReplanRequestPayload,
    TraceStepPayload,
    TraceUsagePayload,
    validate_guidance_step_placement,
)


def validate_terminal_artifact_binding(
    steps: Sequence[TraceStepPayload],
    *,
    tenant_id: str,
    project_id: str,
    user_id: str | None,
    trace_id: UUID,
    graph_run_id: UUID,
) -> None:
    """Fail closed when a protected model artifact is not bound to this terminal trace."""
    for step in steps:
        ref = step.artifact_ref
        if ref is None:
            continue
        identity = ref.identity
        if (
            identity.tenant_id != tenant_id
            or identity.project_id != project_id
            or identity.user_id != user_id
            or identity.trace_id != trace_id
            or identity.graph_run_id != graph_run_id
        ):
            raise ValueError("protected artifact ref does not match terminal trace identity")


class TerminalExecutionTracePayload(StrictPayloadModel):
    """Closed terminal snapshot accepted by Brain durable finalization."""

    schema_version: Literal[
        "contextunity.execution-trace/v1",
        "contextunity.execution-trace/v2",
        "contextunity.execution-trace/v3",
        "contextunity.execution-trace/v4",
        "contextunity.execution-trace/v5",
        "contextunity.execution-trace/v6",
        "contextunity.execution-trace/v7",
    ]
    trace_id: UUID
    graph_run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    agent_id: str = Field(min_length=1, max_length=128)
    session_id: str | None = None
    user_id: str | None = None
    project_id: str = Field(min_length=1, max_length=128)
    graph_name: str = Field(min_length=1, max_length=128)
    registration_hash: str | None = Field(default=None, pattern=r"[0-9a-f]{64}")
    plan_id: str | None = Field(default=None, min_length=1, max_length=128)
    plan_revision: int | None = Field(default=None, ge=0)
    parent_plan_id: str | None = Field(default=None, min_length=1, max_length=128)
    parent_plan_revision: int | None = Field(default=None, ge=0)
    replan_ref: UUID | None = None
    terminal_status: Literal["succeeded", "failed", "cancelled"]
    terminal_reason: Literal[
        "completed",
        "execution_error",
        "security_rejected",
        "verified_success",
        "failed",
        "blocked",
        "budget_exhausted",
        "cancelled",
        "human_review_required",
        "replan_requested",
    ]
    duration_ms: int = Field(ge=0)
    steps: list[TraceStepPayload] = Field(max_length=4096)
    usage: TraceUsagePayload
    prompt_evidence: list[PromptEvidencePayload] = Field(default_factory=list, max_length=64)
    provenance: list[str] = Field(default_factory=list, max_length=64)
    security_flags: list[str] = Field(default_factory=list, max_length=64)
    control_evidence: TraceControlEvidencePayload | None = None
    final_verdict: FinalVerdictPayload | None = None
    digest: str = Field(pattern=r"[0-9a-f]{64}")

    @model_validator(mode="before")
    @classmethod
    def _normalize_v7_brain_reads(cls, value: object) -> object:
        """Validate the v7 JSON wire before reconstructing Brain payload models."""
        if (
            not is_object_dict(value)
            or value.get("schema_version") != "contextunity.execution-trace/v7"
        ):
            return value
        control_evidence = value.get("control_evidence")
        if not is_object_dict(control_evidence):
            return value
        raw_reads = control_evidence.get("brain_reads")
        if raw_reads is None or not is_object_list(raw_reads):
            return value
        normalized_reads: list[object] = []
        for raw_read in raw_reads:
            if not is_object_dict(raw_read):
                return value
            normalized_reads.append(
                BrainReadEvidenceWire.model_validate(raw_read).model_dump(mode="json")
            )
        normalized_control = dict(control_evidence)
        normalized_control["brain_reads"] = normalized_reads
        normalized_trace = dict(value)
        normalized_trace["control_evidence"] = normalized_control
        return normalized_trace

    @model_validator(mode="after")
    def _validate_terminal_shape(self) -> "TerminalExecutionTracePayload":
        if self.usage.provider_details is not None:
            raise ValueError("terminal aggregate usage cannot carry one provider schema")
        if [step.sequence for step in self.steps] != list(range(len(self.steps))):
            raise ValueError("trace steps must have contiguous canonical order")
        step_ids = {step.attempt_id for step in self.steps}
        if any(
            step.parent_attempt_id is not None and step.parent_attempt_id not in step_ids
            for step in self.steps
        ):
            raise ValueError("trace step parent is missing")
        if sum(step.usage.input_tokens for step in self.steps) != self.usage.input_tokens:
            raise ValueError("trace input token total does not match steps")
        if sum(step.usage.output_tokens for step in self.steps) != self.usage.output_tokens:
            raise ValueError("trace output token total does not match steps")
        if sum(step.usage.cost_micros for step in self.steps) != self.usage.cost_micros:
            raise ValueError("trace cost total does not match steps")
        plan_values = (self.plan_id, self.plan_revision)
        if any(value is not None for value in plan_values) and any(
            value is None for value in plan_values
        ):
            raise ValueError("plan correlation requires plan_id and plan_revision")
        parent_values = (self.parent_plan_id, self.parent_plan_revision, self.replan_ref)
        if any(value is not None for value in parent_values) and any(
            value is None for value in parent_values
        ):
            raise ValueError("parent plan lineage requires id, revision, and replan ref")
        if self.parent_plan_id is not None and self.plan_id is None:
            raise ValueError("parent plan lineage requires a current plan correlation")
        guidance_schemas = {
            "contextunity.execution-trace/v3",
            "contextunity.execution-trace/v4",
            "contextunity.execution-trace/v5",
            "contextunity.execution-trace/v6",
            "contextunity.execution-trace/v7",
        }
        if self.schema_version not in guidance_schemas and any(
            step.guidance_evidence is not None for step in self.steps
        ):
            raise ValueError("guidance evidence requires execution trace v3 or newer")
        if self.schema_version in guidance_schemas:
            validate_guidance_step_placement(self.steps)
        artifact_schemas = guidance_schemas - {"contextunity.execution-trace/v3"}
        if self.schema_version not in artifact_schemas and any(
            step.artifact_ref is not None for step in self.steps
        ):
            raise ValueError("protected artifact refs require execution trace v4 or newer")
        has_control = any(step.kind == "control" for step in self.steps)
        is_control_schema = self.schema_version in {
            "contextunity.execution-trace/v5",
            "contextunity.execution-trace/v6",
            "contextunity.execution-trace/v7",
        }
        if (
            has_control != is_control_schema
            and self.schema_version != "contextunity.execution-trace/v7"
        ):
            raise ValueError("control steps require exactly execution trace v5, v6, or v7")
        if is_control_schema and self.control_evidence is None:
            raise ValueError("execution trace v5/v6/v7 requires root control evidence")
        if (
            self.schema_version != "contextunity.execution-trace/v7"
            and self.control_evidence is not None
            and any(
                read.query_kind == "graph_first" or read.retrieval_explanation is not None
                for read in self.control_evidence.brain_reads
            )
        ):
            raise ValueError("graph-first retrieval evidence requires execution trace v7")
        if self.schema_version == "contextunity.execution-trace/v6" and self.final_verdict is None:
            raise ValueError("execution trace v6 requires FinalVerdict")
        if self.final_verdict is not None and self.schema_version not in (
            "contextunity.execution-trace/v6",
            "contextunity.execution-trace/v7",
        ):
            raise ValueError("FinalVerdict requires exactly execution trace v6 or v7")
        if self.final_verdict is not None:
            self.validate_final_verdict(self.final_verdict)
        replan_steps = [
            (step, request) for step in self.steps if (request := step.replan_request) is not None
        ]
        if any(request.run_id != self.graph_run_id for _, request in replan_steps):
            raise ValueError("replan request run identity does not match trace")
        is_replan_terminal = self.terminal_reason == "replan_requested"
        if is_replan_terminal != (len(replan_steps) == 1):
            raise ValueError("replan terminal requires exactly one replan request")
        if is_replan_terminal and self.terminal_status != "failed":
            raise ValueError("replan terminal must close the current run as failed")
        self.validate_replan_steps(replan_steps)
        if is_control_schema:
            self.validate_control_refs()
        validate_terminal_artifact_binding(
            self.steps,
            tenant_id=self.tenant_id,
            project_id=self.project_id,
            user_id=self.user_id,
            trace_id=self.trace_id,
            graph_run_id=self.graph_run_id,
        )
        self.validate_terminal_outcome()
        control = self.control_evidence
        if control is not None and any(
            decision.run_id != self.graph_run_id for decision in control.chronos_decisions
        ):
            raise ValueError("RouterChronos decision run does not match terminal trace")
        return self

    def validate_final_verdict(self, verdict: FinalVerdictPayload) -> None:
        if (
            verdict.terminal_status != self.terminal_status
            or verdict.terminal_reason != self.terminal_reason
            or verdict.duration_ms != self.duration_ms
        ):
            raise ValueError("FinalVerdict terminal outcome does not match trace")
        control = self.control_evidence
        if control is None:
            raise ValueError("FinalVerdict requires root control evidence")
        if (
            verdict.node_attempts != control.node_attempts
            or verdict.model_attempts != control.model_attempts
            or verdict.tool_attempts != control.tool_attempts
            or verdict.input_tokens != self.usage.input_tokens
            or verdict.output_tokens != self.usage.output_tokens
            or verdict.cost_micros != self.usage.cost_micros
        ):
            raise ValueError("FinalVerdict totals do not match terminal trace")
        material = {
            "trace_id": str(self.trace_id),
            "graph_run_id": str(self.graph_run_id),
            "terminal_status": verdict.terminal_status,
            "terminal_reason": verdict.terminal_reason,
            "verifier_ref": verdict.verifier_ref,
            "verifier_evidence_refs": verdict.verifier_evidence_refs,
            "fault_class": verdict.fault_class,
            "attribution_candidates": [str(item) for item in verdict.attribution_candidates],
            "node_attempts": verdict.node_attempts,
            "model_attempts": verdict.model_attempts,
            "tool_attempts": verdict.tool_attempts,
            "input_tokens": verdict.input_tokens,
            "output_tokens": verdict.output_tokens,
            "cost_micros": verdict.cost_micros,
            "duration_ms": verdict.duration_ms,
        }
        computed = hashlib.sha256(
            json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if verdict.verdict_digest != computed:
            raise ValueError("FinalVerdict digest mismatch")

    def validate_replan_steps(
        self, replan_steps: Sequence[tuple[TraceStepPayload, TraceReplanRequestPayload]]
    ) -> None:
        node_names = {step.name for step in self.steps if step.kind == "node"}
        for step, request in replan_steps:
            if (
                request.plan_id,
                request.plan_revision,
                request.parent_plan_id,
                request.parent_plan_revision,
                request.prior_replan_ref,
            ) != (
                self.plan_id,
                self.plan_revision,
                self.parent_plan_id,
                self.parent_plan_revision,
                self.replan_ref,
            ):
                raise ValueError("replan request plan lineage does not match trace")
            if not set((*request.failed_task_ids, *request.stalled_task_ids)).issubset(node_names):
                raise ValueError("replan task ids must identify trace node steps")
            control = self.control_evidence
            if control is None:
                raise ValueError("replan request requires root control evidence")
            if not set(request.fault_refs).issubset(control.fault_refs):
                raise ValueError("replan fault refs must be present in control evidence")
            if not set(request.effect_receipt_refs).issubset(control.effect_receipt_refs):
                raise ValueError("replan effect refs must be present in control evidence")
            required_refs = {
                f"policy:{request.policy_digest}",
                f"verifier:{request.verifier_ref}",
                *(f"fault:{item}" for item in request.fault_refs),
                *(f"effect:{item}" for item in request.effect_receipt_refs),
            }
            if not required_refs.issubset(step.evidence_refs):
                raise ValueError("replan request refs must be present on the control step")

    def validate_control_refs(self) -> None:
        control = self.control_evidence
        if control is None:
            raise ValueError("execution trace v5 requires root control evidence")
        root_fault_refs = {f"fault:{item}" for item in control.fault_refs}
        root_effect_refs = {f"effect:{item}" for item in control.effect_receipt_refs}
        for step in self.steps:
            fault_refs = {ref for ref in step.evidence_refs if ref.startswith("fault:")}
            effect_refs = {ref for ref in step.evidence_refs if ref.startswith("effect:")}
            if not fault_refs.issubset(root_fault_refs):
                raise ValueError("control step fault refs must be present in control evidence")
            if not effect_refs.issubset(root_effect_refs):
                raise ValueError("control step effect refs must be present in control evidence")

    def validate_terminal_outcome(self) -> None:
        if self.schema_version == "contextunity.execution-trace/v1":
            consistent = (
                self.terminal_status == "succeeded"
                and self.terminal_reason == "completed"
                or self.terminal_status == "cancelled"
                and self.terminal_reason == "cancelled"
                or self.terminal_status == "failed"
                and self.terminal_reason
                in ("execution_error", "budget_exhausted", "security_rejected")
            )
        else:
            consistent = (
                self.terminal_status == "succeeded"
                and self.terminal_reason == "verified_success"
                or self.terminal_status == "cancelled"
                and self.terminal_reason == "cancelled"
                or self.terminal_status == "failed"
                and self.terminal_reason
                in (
                    "failed",
                    "blocked",
                    "budget_exhausted",
                    "human_review_required",
                    "replan_requested",
                )
            )
        if not consistent:
            raise ValueError("terminal status and reason are inconsistent")


class LogTracePayload(StrictPayloadModel):
    """Payload for LogTrace RPC."""

    tenant_id: str | None = None
    agent_id: str | None = None
    session_id: str | None = None
    user_id: str | None = None
    graph_name: str | None = None
    tool_calls: list[JsonDict] = Field(default_factory=list)
    token_usage: JsonDict = Field(default_factory=dict)
    timing_ms: int | None = None
    security_flags: JsonDict = Field(default_factory=dict)
    metadata: JsonDict = Field(default_factory=dict)
    provenance: list[str] = Field(default_factory=list)
    terminal_trace: TerminalExecutionTracePayload | None = None

    @model_validator(mode="after")
    def _select_trace_contract(self) -> "LogTracePayload":
        if self.terminal_trace is None:
            if not self.tenant_id or not self.agent_id:
                raise ValueError("legacy trace requires tenant_id and agent_id")
            return self
        legacy_values = (
            self.tenant_id,
            self.agent_id,
            self.session_id,
            self.user_id,
            self.graph_name,
            self.tool_calls,
            self.token_usage,
            self.timing_ms,
            self.security_flags,
            self.metadata,
            self.provenance,
        )
        if any(value not in (None, "", [], {}) for value in legacy_values):
            raise ValueError("terminal trace cannot include legacy open-content fields")
        return self


__all__ = ["LogTracePayload", "TerminalExecutionTracePayload", "validate_terminal_artifact_binding"]

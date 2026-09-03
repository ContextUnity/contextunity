"""Closed execution-trace step payloads and their local validation."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Annotated, Literal
from uuid import UUID

from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence
from contextunity.core.sdk.execution_trace_artifacts import ExecutionTraceArtifactRef
from contextunity.core.sdk.provider_usage import (
    ProviderUsageDetails,
    trusted_provider_usage_schema,
)
from contextunity.core.sdk.types import (
    USER_PROMPT_REDACTED_PREVIEW,
    StrictPayloadModel,
    TraceControlAction,
    TraceControlReason,
)
from contextunity.core.types import is_object_dict
from pydantic import Field, StringConstraints, field_validator, model_validator

CanonicalEvidenceRef = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$",
    ),
]
_EVIDENCE_REF_PATTERNS = (
    re.compile(r"policy:[0-9a-f]{64}"),
    re.compile(r"verifier:node:[A-Za-z0-9][A-Za-z0-9._:@/-]{0,110}"),
    re.compile(
        r"(?:fault|effect|synapse):[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
    ),
)


class TraceUsagePayload(StrictPayloadModel):
    """Router-normalized token and cost accounting."""

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_micros: int = Field(ge=0)
    provider_details: ProviderUsageDetails | None = None

    @field_validator("provider_details", mode="before")
    @classmethod
    def normalize_provider_detail_wire(cls, value: object) -> object:
        """Narrow canonical decimal uint64 strings after ContextUnit transport."""
        if value is None or isinstance(value, ProviderUsageDetails):
            return value
        if not is_object_dict(value):
            return value
        values = value.get("values")
        if not is_object_dict(values):
            return value
        normalized: dict[str, int] = {}
        for key, counter in values.items():
            if isinstance(counter, bool):
                return value
            if isinstance(counter, int):
                normalized[key] = counter
                continue
            if (
                isinstance(counter, str)
                and counter
                and counter.isascii()
                and counter.isdecimal()
                and (counter == "0" or not counter.startswith("0"))
            ):
                normalized[key] = int(counter)
                continue
            return value
        return {"schema_id": value.get("schema_id"), "values": normalized}

    @model_validator(mode="after")
    def validate_provider_details(self) -> "TraceUsagePayload":
        details = self.provider_details
        if details is not None:
            schema = trusted_provider_usage_schema(details.schema_id)
            details.validate_against(
                schema,
                input_tokens=self.input_tokens,
                output_tokens=self.output_tokens,
            )
        return self


class PromptEvidencePayload(StrictPayloadModel):
    """Bounded preview or exact registered-prompt reference."""

    role: Literal["user", "system"]
    prompt_ref: str | None = None
    prompt_version: str | None = None
    redacted_preview: str = Field(max_length=512)
    redaction_policy_version: Literal["contextunity.prompt-redaction/v1"]

    @model_validator(mode="after")
    def _validate_prompt_evidence(self) -> "PromptEvidencePayload":
        if (self.prompt_ref is None) != (self.prompt_version is None):
            raise ValueError("prompt_ref and prompt_version must be provided together")
        if self.role == "system" and self.prompt_ref is None:
            raise ValueError("system prompt evidence requires exact ref and version")
        if self.role == "user" and self.redacted_preview != USER_PROMPT_REDACTED_PREVIEW:
            raise ValueError("user prompt evidence must use the closed redacted preview")
        sensitive = re.compile(
            r"(?i)(bearer\s+\S+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S+|"
            r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})"
        )
        if sensitive.search(self.redacted_preview):
            raise ValueError("redacted preview contains sensitive content")
        return self


class TraceReplanRequestPayload(StrictPayloadModel):
    """Terminal bounded Phase-4 evidence for a future replanning authority."""

    run_id: UUID
    reason: TraceControlReason
    verifier_ref: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$",
    )
    policy_digest: str = Field(pattern=r"[0-9a-f]{64}")
    plan_id: str | None = Field(default=None, min_length=1, max_length=128)
    plan_revision: int | None = Field(default=None, ge=0)
    parent_plan_id: str | None = Field(default=None, min_length=1, max_length=128)
    parent_plan_revision: int | None = Field(default=None, ge=0)
    prior_replan_ref: UUID | None = None
    failed_task_ids: list[str] = Field(default_factory=list, max_length=64)
    stalled_task_ids: list[str] = Field(default_factory=list, max_length=64)
    remaining_provider_attempts: int = Field(ge=0)
    remaining_node_attempts: int = Field(ge=0)
    remaining_graph_cycles: int = Field(ge=0)
    remaining_side_effect_attempts: int = Field(ge=0)
    remaining_input_tokens: int = Field(ge=0)
    remaining_output_tokens: int = Field(ge=0)
    remaining_cost_micros: int = Field(ge=0)
    remaining_wall_time_ms: int = Field(ge=0)
    fault_refs: list[UUID] = Field(default_factory=list, max_length=64)
    effect_receipt_refs: list[UUID] = Field(default_factory=list, max_length=64)
    progress_hashes: list[str] = Field(default_factory=list, max_length=64)
    stagnation_hashes: list[str] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def validate_replan_shape(self) -> "TraceReplanRequestPayload":
        plan_values = (self.plan_id, self.plan_revision)
        if any(value is not None for value in plan_values) and any(
            value is None for value in plan_values
        ):
            raise ValueError("replan plan correlation requires id and revision")
        parent_values = (
            self.parent_plan_id,
            self.parent_plan_revision,
            self.prior_replan_ref,
        )
        if any(value is not None for value in parent_values) and any(
            value is None for value in parent_values
        ):
            raise ValueError("replan parent lineage requires id, revision, and ref")
        if self.parent_plan_id is not None and self.plan_id is None:
            raise ValueError("replan parent lineage requires current plan correlation")
        identifier = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]*")
        for task_id in (*self.failed_task_ids, *self.stalled_task_ids):
            if len(task_id) > 128 or identifier.fullmatch(task_id) is None:
                raise ValueError("replan task ids must be closed identifiers")
        for digest in (*self.progress_hashes, *self.stagnation_hashes):
            if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
                raise ValueError("replan progress evidence must be SHA-256 digests")
        return self


class TraceStepPayload(StrictPayloadModel):
    """Closed ordered execution step without request/result content."""

    sequence: int = Field(ge=0)
    attempt_id: UUID
    invocation_id: UUID | None = None
    parent_attempt_id: UUID | None = None
    kind: Literal["node", "model", "tool", "control"]
    name: str = Field(min_length=1, max_length=128, pattern=r"[A-Za-z0-9][A-Za-z0-9._:@/-]*")
    status: Literal["succeeded", "failed", "cancelled"]
    duration_ms: int = Field(ge=0)
    usage: TraceUsagePayload
    prompt_evidence: PromptEvidencePayload | None = None
    guidance_evidence: AgenticGuidanceEvidence | None = None
    artifact_ref: ExecutionTraceArtifactRef | None = None
    error_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"[A-Za-z0-9][A-Za-z0-9._:@/-]*",
    )
    control_action: TraceControlAction | None = None
    control_reason: TraceControlReason | None = None
    evidence_refs: list[CanonicalEvidenceRef] = Field(default_factory=list, max_length=64)
    replan_request: TraceReplanRequestPayload | None = None

    @field_validator("evidence_refs")
    @classmethod
    def validate_evidence_ref_kinds(
        cls, refs: list[CanonicalEvidenceRef]
    ) -> list[CanonicalEvidenceRef]:
        if any(
            not any(pattern.fullmatch(ref) for pattern in _EVIDENCE_REF_PATTERNS) for ref in refs
        ):
            raise ValueError("control evidence ref uses an unsupported closed reference kind")
        return refs

    @model_validator(mode="after")
    def validate_guidance_kind(self) -> "TraceStepPayload":
        """Reject model-policy evidence on node or tool attempts."""
        if self.kind != "model" and self.guidance_evidence is not None:
            raise ValueError("guidance evidence is allowed only on model steps")
        if self.kind != "model" and self.usage.provider_details is not None:
            raise ValueError("provider usage details are allowed only on model steps")
        if self.kind != "model" and self.artifact_ref is not None:
            raise ValueError("protected artifact refs are allowed only on model steps")
        if self.artifact_ref is not None:
            if self.artifact_ref.identity.provider_attempt_id != self.attempt_id:
                raise ValueError("protected artifact ref does not match model attempt")
            if self.invocation_id != self.artifact_ref.identity.invocation_id:
                raise ValueError("protected artifact ref does not match model invocation")
        if self.status == "succeeded" and self.error_code is not None:
            raise ValueError("successful trace step cannot carry an error code")
        control_fields = self.control_action is not None or self.control_reason is not None
        if self.kind == "control":
            if not control_fields or self.control_action is None or self.control_reason is None:
                raise ValueError("control step requires action and reason")
            if not self.evidence_refs:
                raise ValueError("control step requires evidence refs")
            if (self.control_action == "request_replan") != (self.replan_request is not None):
                raise ValueError("request_replan action requires exactly one replan request")
            if (
                self.replan_request is not None
                and self.replan_request.reason != self.control_reason
            ):
                raise ValueError("replan request reason does not match control reason")
        elif control_fields or self.evidence_refs or self.replan_request is not None:
            raise ValueError("control fields are allowed only on control steps")
        return self


def validate_guidance_step_placement(steps: Sequence[TraceStepPayload]) -> None:
    """Reject guidance outside logical model attempts in a v3 Trace."""
    steps_by_id = {step.attempt_id: step for step in steps}
    for step in steps:
        evidence = step.guidance_evidence
        if step.kind != "model":
            if evidence is not None:
                raise ValueError("guidance evidence is allowed only on model steps")
            continue
        parent = (
            steps_by_id.get(step.parent_attempt_id) if step.parent_attempt_id is not None else None
        )
        is_fallback_child = parent is not None and parent.kind == "model"
        if is_fallback_child and evidence is not None:
            raise ValueError("fallback provider child must reuse logical guidance evidence")
        if not is_fallback_child and evidence is None:
            raise ValueError("logical model step requires guidance evidence")


__all__ = [
    "CanonicalEvidenceRef",
    "PromptEvidencePayload",
    "TraceReplanRequestPayload",
    "TraceStepPayload",
    "TraceUsagePayload",
    "validate_guidance_step_placement",
]

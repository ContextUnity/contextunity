"""Typed application port for durable terminal execution-trace finalization."""

from __future__ import annotations

from typing import Protocol

from contextunity.core.sdk.execution_trace import terminal_trace_with_digest
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import (
    AgenticGuidanceDescriptorWire,
    AgenticGuidanceEvidenceWire,
    BrainReadEvidenceWire,
    BrainReadEvidenceWirePayload,
    ChronosDecisionWire,
    ExecutionTraceArtifactIdentityWire,
    ExecutionTraceArtifactRefWire,
    FinalVerdictWire,
    GraphCycleWire,
    PromptEvidenceWire,
    ProviderUsageDetailsWire,
    TerminalTraceContentWire,
    TerminalTraceWire,
    ToolEffectReceiptWire,
    TraceControlEvidenceWire,
    TraceReplanRequestWire,
    TraceStepWire,
    TraceUsageWire,
)

from contextunity.router.cortex.brain_reads.graph_first_evidence import GraphFirstBrainReadEvidence
from contextunity.router.modules.observability.run_evidence import (
    NormalizedUsage,
    TerminalTraceSnapshot,
)


class FinalizeExecutionTrace(Protocol):
    """Application port backed by Brain's existing LogTrace RPC."""

    async def finalize(
        self,
        snapshot: TerminalTraceSnapshot,
        *,
        agent_id: str,
        session_id: str | None,
        user_id: str | None,
    ) -> TraceFinalizationReceipt:
        """Create or deduplicate one terminal trace."""
        ...


def _usage_wire(usage: NormalizedUsage) -> TraceUsageWire:
    wire: TraceUsageWire = {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost_micros": usage.cost_micros,
    }
    if usage.provider_details is not None:
        provider_wire: ProviderUsageDetailsWire = {
            "schema_id": usage.provider_details.schema_id,
            # ContextUnit Struct represents JSON numbers as doubles. Canonical
            # decimal strings preserve uint64 exactness until Brain validates
            # and narrows them back to integers.
            "values": {key: str(value) for key, value in usage.provider_details.values.items()},
        }
        wire["provider_details"] = provider_wire
    return wire


def _brain_read_payload(wire: BrainReadEvidenceWire) -> BrainReadEvidenceWirePayload:
    """Encode a validated closed Brain-read model as its L3 JSON payload."""
    retrieval_explanation = wire.retrieval_explanation
    payload: BrainReadEvidenceWirePayload = {
        "query_kind": wire.query_kind,
        "requested_depth": wire.requested_depth,
        "effective_depth": wire.effective_depth,
        "outcome": wire.outcome,
        "degraded": wire.degraded,
        "queue_wait_ms": wire.queue_wait_ms,
        "duration_ms": wire.duration_ms,
        "retryable": wire.retryable,
        "fault_ref": wire.fault_ref,
    }
    if retrieval_explanation is not None:
        payload["retrieval_explanation"] = {
            "outcome": retrieval_explanation.outcome,
            "source": retrieval_explanation.source,
            "fallback": retrieval_explanation.fallback,
            "matched_ref_count": retrieval_explanation.matched_ref_count,
        }
    serialized = wire.model_dump(mode="json")
    if retrieval_explanation is None:
        serialized.pop("retrieval_explanation", None)
    if serialized != payload:
        raise ValueError("Brain-read trace model did not serialize to its closed payload")
    return payload


def terminal_trace_wire(
    snapshot: TerminalTraceSnapshot,
    *,
    agent_id: str,
    session_id: str | None,
    user_id: str | None,
) -> TerminalTraceWire:
    """Project a snapshot into canonical raw-content-free Brain wire data."""
    identity = snapshot.identity
    steps: list[TraceStepWire] = []
    for step in snapshot.steps:
        step_wire: TraceStepWire = {
            "sequence": step.sequence,
            "attempt_id": str(step.attempt_id),
            "kind": step.kind,
            "name": step.name,
            "status": step.status,
            "duration_ms": step.duration_ms,
            "usage": _usage_wire(step.usage),
        }
        if step.invocation_id is not None:
            step_wire["invocation_id"] = str(step.invocation_id)
        if step.parent_attempt_id is not None:
            step_wire["parent_attempt_id"] = str(step.parent_attempt_id)
        if step.error_code is not None:
            step_wire["error_code"] = step.error_code
        if step.control_action is not None:
            step_wire["control_action"] = step.control_action
        if step.control_reason is not None:
            step_wire["control_reason"] = step.control_reason
        if step.evidence_refs:
            step_wire["evidence_refs"] = list(step.evidence_refs)
        replan = step.replan_request
        if replan is not None:
            replan_wire: TraceReplanRequestWire = {
                "run_id": str(replan.run_id),
                "reason": replan.reason,
                "verifier_ref": replan.verifier_ref,
                "policy_digest": replan.policy_digest.value,
                "failed_task_ids": list(replan.failed_task_ids),
                "stalled_task_ids": list(replan.stalled_task_ids),
                "remaining_provider_attempts": replan.remaining_provider_attempts,
                "remaining_node_attempts": replan.remaining_node_attempts,
                "remaining_graph_cycles": replan.remaining_graph_cycles,
                "remaining_side_effect_attempts": replan.remaining_side_effect_attempts,
                "remaining_input_tokens": replan.remaining_input_tokens,
                "remaining_output_tokens": replan.remaining_output_tokens,
                "remaining_cost_micros": replan.remaining_cost_micros,
                "remaining_wall_time_ms": replan.remaining_wall_time_ms,
                "fault_refs": [str(ref.ref_id) for ref in replan.fault_refs],
                "effect_receipt_refs": [str(ref.ref_id) for ref in replan.effect_receipt_refs],
                "progress_hashes": [item.value for item in replan.progress_hashes],
                "stagnation_hashes": [item.value for item in replan.stagnation_hashes],
            }
            plan = replan.plan_correlation
            if plan is not None:
                replan_wire["plan_id"] = plan.plan_id
                replan_wire["plan_revision"] = plan.revision
                if plan.parent_plan_id is not None:
                    replan_wire["parent_plan_id"] = plan.parent_plan_id
                    if plan.parent_revision is None or plan.replan_ref is None:
                        raise ValueError("replan plan lineage is incomplete")
                    replan_wire["parent_plan_revision"] = plan.parent_revision
                    replan_wire["prior_replan_ref"] = str(plan.replan_ref)
            step_wire["replan_request"] = replan_wire
        guidance = step.guidance_evidence
        if guidance is not None:
            descriptor_wire: AgenticGuidanceDescriptorWire | None = None
            if guidance.descriptor is not None:
                descriptor_wire = {
                    "artifact_id": guidance.descriptor.artifact_id,
                    "artifact_version": guidance.descriptor.artifact_version,
                    "content_digest": guidance.descriptor.content_digest,
                    "release_id": guidance.descriptor.release_id,
                }
            guidance_wire: AgenticGuidanceEvidenceWire = {
                "origin": guidance.origin.value,
                "purpose": guidance.purpose.value,
                "mode": guidance.mode.value,
                "outcome": guidance.outcome,
                "policy_version": guidance.policy_version,
                "policy_digest": guidance.policy_digest,
                "descriptor": descriptor_wire,
            }
            step_wire["guidance_evidence"] = guidance_wire
        artifact = step.artifact_ref
        if artifact is not None:
            artifact_user_id = artifact.identity.user_id
            if not artifact_user_id:
                raise ValueError("protected artifact identity requires a user_id")
            artifact_identity: ExecutionTraceArtifactIdentityWire = {
                "tenant_id": artifact.identity.tenant_id,
                "project_id": artifact.identity.project_id,
                "user_id": artifact_user_id,
                "trace_id": str(artifact.identity.trace_id),
                "graph_run_id": str(artifact.identity.graph_run_id),
                "invocation_id": str(artifact.identity.invocation_id),
                "provider_attempt_id": str(artifact.identity.provider_attempt_id),
                "artifact_kind": artifact.identity.artifact_kind,
            }
            artifact_wire: ExecutionTraceArtifactRefWire = {
                "artifact_id": str(artifact.artifact_id),
                "identity": artifact_identity,
                "capture_state": artifact.capture_state,
                "storage_state": artifact.storage_state,
                "request_bytes": artifact.request_bytes,
                "response_bytes": artifact.response_bytes,
            }
            if artifact.content_digest is not None:
                artifact_wire["content_digest"] = artifact.content_digest
            step_wire["artifact_ref"] = artifact_wire
        steps.append(step_wire)
    prompts: list[PromptEvidenceWire] = []
    for evidence in snapshot.prompt_evidence:
        item: PromptEvidenceWire = {
            "role": evidence.role,
            "redacted_preview": evidence.redacted_preview,
            "redaction_policy_version": evidence.redaction_policy_version,
        }
        if evidence.prompt_ref is not None:
            item["prompt_ref"] = evidence.prompt_ref
            prompt_version = evidence.prompt_version
            if prompt_version is None:
                raise ValueError("prompt evidence version is missing")
            item["prompt_version"] = prompt_version
        prompts.append(item)
    schema_version = (
        "contextunity.execution-trace/v7"
        if any(read.query_kind == "graph_first" for read in snapshot.control_evidence.brain_reads)
        else "contextunity.execution-trace/v6"
        if snapshot.final_verdict is not None
        else "contextunity.execution-trace/v5"
        if any(step.kind == "control" for step in snapshot.steps)
        else "contextunity.execution-trace/v4"
        if any(step.artifact_ref is not None for step in snapshot.steps)
        else "contextunity.execution-trace/v3"
    )
    content: TerminalTraceContentWire = {
        "schema_version": schema_version,
        "trace_id": str(identity.trace_id),
        "graph_run_id": str(identity.run_id),
        "tenant_id": identity.tenant_id,
        "agent_id": agent_id,
        "session_id": session_id,
        "user_id": user_id,
        "project_id": identity.project_id,
        "graph_name": identity.graph_id,
        "terminal_status": snapshot.terminal_status,
        "terminal_reason": snapshot.terminal_reason.value,
        "duration_ms": snapshot.duration_ms,
        "steps": steps,
        "usage": _usage_wire(snapshot.usage),
        "prompt_evidence": prompts,
        "provenance": list(snapshot.provenance),
        "security_flags": list(snapshot.security_flags),
    }
    control = snapshot.control_evidence
    effect_receipts: list[ToolEffectReceiptWire] = []
    for receipt in control.effect_receipts:
        effect_receipts.append(
            {
                "receipt_id": str(receipt.receipt_id),
                "operation_id": str(receipt.operation_id),
                "idempotency_key": str(receipt.idempotency_key),
                "effect_state": receipt.effect_state,
                "replay_safe": receipt.replay_safe,
                "adapter_id": receipt.adapter_id,
                "capability_id": receipt.capability_id,
                "effect_or_result_hash": receipt.effect_or_result_hash,
            }
        )
    graph_cycle_refs: list[GraphCycleWire] = [
        {"cycle_id": str(cycle.cycle_id), "sequence": cycle.sequence}
        for cycle in control.graph_cycle_refs
    ]
    chronos_decisions: list[ChronosDecisionWire] = [
        {
            "run_id": str(decision.run_id),
            "sequence": decision.sequence,
            "kind": decision.kind,
            "elapsed_ms": decision.elapsed_ms,
            "deadline_ms": decision.deadline_ms,
        }
        for decision in control.chronos_decisions
    ]
    brain_reads: list[BrainReadEvidenceWirePayload] = []
    for evidence in control.brain_reads:
        explanation = (
            evidence.retrieval_explanation
            if isinstance(evidence, GraphFirstBrainReadEvidence)
            else None
        )
        brain_read_wire = BrainReadEvidenceWire(
            query_kind=evidence.query_kind,
            requested_depth=evidence.requested_depth,
            effective_depth=evidence.effective_depth,
            outcome=evidence.outcome,
            degraded=evidence.degraded,
            queue_wait_ms=evidence.queue_wait_ms,
            duration_ms=evidence.duration_ms,
            retryable=evidence.retryable,
            fault_ref=str(evidence.fault_ref.ref_id) if evidence.fault_ref is not None else None,
            retrieval_explanation=explanation,
        )
        brain_reads.append(_brain_read_payload(brain_read_wire))
    control_evidence: TraceControlEvidenceWire = {
        "node_attempts": control.node_attempts,
        "failed_node_attempts": control.failed_node_attempts,
        "model_attempts": control.model_attempts,
        "failed_model_attempts": control.failed_model_attempts,
        "tool_attempts": control.tool_attempts,
        "failed_tool_attempts": control.failed_tool_attempts,
        "graph_cycles": control.graph_cycles,
        "contribution_refs": [str(ref.ref_id) for ref in control.contribution_refs],
        "invalid_contribution_refs": [str(ref.ref_id) for ref in control.invalid_contribution_refs],
        "fault_refs": [str(ref.ref_id) for ref in control.fault_refs],
        "effect_receipt_refs": [str(ref.ref_id) for ref in control.effect_receipt_refs],
        "effect_receipts": effect_receipts,
        "fan_in_refs": [str(ref.ref_id) for ref in control.fan_in_refs],
        "graph_cycle_refs": graph_cycle_refs,
        "chronos_decisions": chronos_decisions,
        "brain_reads": brain_reads,
    }
    content["control_evidence"] = control_evidence
    verdict = snapshot.final_verdict
    if verdict is not None:
        final_wire: FinalVerdictWire = {
            "verdict_digest": verdict.verdict_digest.value,
            "terminal_status": verdict.terminal_status,
            "terminal_reason": verdict.terminal_reason.value,
            "verifier_ref": verdict.verifier_ref,
            "verifier_evidence_refs": list(verdict.verifier_evidence_refs),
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
        content["final_verdict"] = final_wire
    if identity.registration_hash is not None:
        content["registration_hash"] = identity.registration_hash.value
    plan = identity.plan_correlation
    if plan is not None:
        content["plan_id"] = plan.plan_id
        content["plan_revision"] = plan.revision
        if plan.parent_plan_id is not None:
            content["parent_plan_id"] = plan.parent_plan_id
            parent_revision = plan.parent_revision
            replan_ref = plan.replan_ref
            if parent_revision is None or replan_ref is None:
                raise ValueError("plan correlation parent lineage is incomplete")
            content["parent_plan_revision"] = parent_revision
            content["replan_ref"] = str(replan_ref)
    return terminal_trace_with_digest(content)


class BrainExecutionTraceFinalizer:
    """Production adapter using the tenant-scoped Brain SDK client."""

    async def finalize(
        self,
        snapshot: TerminalTraceSnapshot,
        *,
        agent_id: str,
        session_id: str | None,
        user_id: str | None,
    ) -> TraceFinalizationReceipt:
        from contextunity.router.modules.tools.brain_trace_tools import (
            get_brain_trace_client,
        )

        wire = terminal_trace_wire(
            snapshot,
            agent_id=agent_id,
            session_id=session_id,
            user_id=user_id,
        )
        brain = get_brain_trace_client(snapshot.identity.tenant_id)
        return await brain.finalize_execution_trace(terminal_trace=wire)


__all__ = [
    "BrainExecutionTraceFinalizer",
    "FinalizeExecutionTrace",
    "terminal_trace_wire",
]

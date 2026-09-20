"""Terminal snapshot adaptation into the existing Brain trace boundary."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from uuid import UUID

import pytest
from contextunity.core.sdk.agentic_guidance import InvocationOrigin
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
)
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import GraphFirstRetrievalExplanationWire, TerminalTraceWire

from contextunity.router.cortex.brain_reads.graph_first_evidence import GraphFirstBrainReadEvidence
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.observability.run_evidence import (
    BrainReadEvidence,
    ChronosDecision,
    ControlEvidenceSnapshot,
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
    FinalVerdict,
    GraphCycle,
    NormalizedUsage,
    PlanCorrelation,
    TerminalReason,
    TerminalTraceSnapshot,
    TraceStep,
)
from contextunity.router.modules.tools import brain_trace_tools
from contextunity.router.service.mixins.execution.execution_trace_finalization import (
    terminal_trace_wire,
)
from contextunity.router.service.mixins.execution.trace_persistence import (
    finalize_terminal_trace,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload

RUN_ID = UUID("10000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("20000000-0000-4000-8000-000000000002")
CYCLE_ID = UUID("30000000-0000-4000-8000-000000000003")


def _control_snapshot() -> ControlEvidenceSnapshot:
    return ControlEvidenceSnapshot(
        node_attempts=1,
        active_node_attempts=0,
        failed_node_attempts=0,
        model_attempts=0,
        active_model_attempts=0,
        failed_model_attempts=0,
        tool_attempts=0,
        active_tool_attempts=0,
        failed_tool_attempts=0,
        graph_cycles=1,
        input_tokens=0,
        output_tokens=0,
        cost_micros=0,
        progress_hashes=(),
        stagnation_hashes=(),
        contribution_refs=(),
        invalid_contribution_refs=(),
        fault_refs=(),
        effect_receipt_refs=(),
        graph_cycle_refs=(GraphCycle(cycle_id=CYCLE_ID, sequence=0),),
        chronos_decisions=(
            ChronosDecision(
                run_id=RUN_ID,
                sequence=0,
                kind="run_started",
                elapsed_ms=0,
                deadline_ms=1_000,
            ),
            ChronosDecision(
                run_id=RUN_ID,
                sequence=1,
                kind="schedule_eligible",
                elapsed_ms=0,
                deadline_ms=1_000,
            ),
        ),
    )


def _terminal(*, graph_id: str = "project:project-1:graph-1") -> TerminalTraceSnapshot:
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id=graph_id,
        run_id=RUN_ID,
        trace_id=TRACE_ID,
        registration_hash=EvidenceHash("a" * 64),
        plan_correlation=PlanCorrelation(
            plan_id="plan-2",
            revision=2,
            parent_plan_id="plan-1",
            parent_revision=1,
            replan_ref=UUID("30000000-0000-4000-8000-000000000004"),
        ),
    )
    return TerminalTraceSnapshot(
        identity=identity,
        correlation=CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
        control_evidence=_control_snapshot(),
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )


@dataclass
class _RecordingBrainTraceClient:
    """Record the external Brain trace port's typed wire payloads."""

    forwarded: list[TerminalTraceWire] = field(default_factory=list)

    async def finalize_execution_trace(
        self, *, terminal_trace: TerminalTraceWire
    ) -> TraceFinalizationReceipt:
        self.forwarded.append(terminal_trace)
        return {
            "trace_id": str(TRACE_ID),
            "graph_run_id": str(RUN_ID),
            "digest": terminal_trace["digest"],
            "outcome": "created",
        }


def _install_recording_brain_trace_client(
    monkeypatch: pytest.MonkeyPatch,
) -> _RecordingBrainTraceClient:
    client = _RecordingBrainTraceClient()

    def get_brain_client(_: str) -> _RecordingBrainTraceClient:
        return client

    monkeypatch.setattr(brain_trace_tools, "get_brain_trace_client", get_brain_client)
    return client


def test_terminal_wire_carries_guidance_metadata_without_instruction_content() -> None:
    policy = AgenticGuidancePolicy(default_agentic_guidance_release())
    evidence = policy.resolve(InvocationOrigin.GRAPH_LLM_NODE)
    forbidden_evidence = policy.resolve(InvocationOrigin.PLATFORM_INTENT)
    control = replace(
        _control_snapshot(),
        node_attempts=0,
        model_attempts=2,
        input_tokens=2,
        output_tokens=1,
    )
    snapshot = replace(
        _terminal(),
        control_evidence=control,
        steps=(
            TraceStep(
                sequence=0,
                attempt_id=UUID("40000000-0000-4000-8000-000000000004"),
                kind="model",
                name="test/model",
                status="succeeded",
                duration_ms=3,
                usage=NormalizedUsage(input_tokens=2, output_tokens=1),
                guidance_evidence=evidence,
            ),
            TraceStep(
                sequence=1,
                attempt_id=UUID("50000000-0000-4000-8000-000000000005"),
                kind="model",
                name="test/classifier",
                status="succeeded",
                duration_ms=1,
                guidance_evidence=forbidden_evidence,
            ),
        ),
        usage=NormalizedUsage(input_tokens=2, output_tokens=1),
    )

    wire = terminal_trace_wire(snapshot, agent_id="agent-1", session_id=None, user_id=None)

    guidance = wire["steps"][0].get("guidance_evidence")
    assert guidance is not None
    assert guidance["origin"] == "graph_llm_node"
    assert guidance["outcome"] == "applied_once"
    assert guidance["descriptor"] is not None
    assert guidance["descriptor"]["artifact_id"] == "core.agentic-ethos"
    forbidden = wire["steps"][1].get("guidance_evidence")
    assert forbidden is not None
    assert forbidden["outcome"] == "not_applicable"
    assert forbidden["descriptor"] is None
    assert set(guidance) == {
        "origin",
        "purpose",
        "mode",
        "outcome",
        "policy_version",
        "policy_digest",
        "descriptor",
    }
    assert set(forbidden) == set(guidance)
    assert forbidden["descriptor"] is None


def test_terminal_wire_v1_carries_closed_final_verdict_without_q_instruction() -> None:
    candidate = UUID("60000000-0000-4000-8000-000000000006")
    snapshot = replace(
        _terminal(),
        final_verdict=FinalVerdict(
            verdict_digest=EvidenceHash("b" * 64),
            terminal_status="succeeded",
            terminal_reason=TerminalReason.VERIFIED_SUCCESS,
            verifier_ref="node:verifier",
            verifier_evidence_refs=("policy:" + "c" * 64, "progress:" + "d" * 64),
            fault_class=None,
            attribution_candidates=(candidate,),
            node_attempts=1,
            model_attempts=0,
            tool_attempts=0,
            input_tokens=0,
            output_tokens=0,
            cost_micros=0,
            duration_ms=0,
        ),
    )

    wire = terminal_trace_wire(snapshot, agent_id="agent-1", session_id=None, user_id=None)

    assert wire["schema_version"] == "contextunity.execution-trace/v1"
    assert wire.get("source_scope_path") == _terminal().identity.source_scope_path
    final_verdict = wire.get("final_verdict")
    assert final_verdict is not None
    assert final_verdict["attribution_candidates"] == [str(candidate)]
    assert set(final_verdict) == {
        "verdict_digest",
        "terminal_status",
        "terminal_reason",
        "verifier_ref",
        "verifier_evidence_refs",
        "fault_class",
        "attribution_candidates",
        "node_attempts",
        "model_attempts",
        "tool_attempts",
        "input_tokens",
        "output_tokens",
        "cost_micros",
        "duration_ms",
    }


def test_control_snapshot_rejects_dangling_brain_read_fault_ref() -> None:
    fault_ref = FaultRef(UUID("40000000-0000-4000-8000-000000000004"))
    evidence = BrainReadEvidence(
        query_kind="memory_read",
        requested_depth="deep",
        effective_depth="shallow",
        outcome="executed",
        degraded=True,
        queue_wait_ms=2,
        duration_ms=9,
        retryable=True,
        fault_ref=fault_ref,
    )
    with pytest.raises(ValueError, match="Brain-read fault_ref"):
        replace(_control_snapshot(), brain_reads=(evidence,))


def test_terminal_wire_contains_bounded_brain_read_evidence() -> None:
    fault_id = UUID("40000000-0000-4000-8000-000000000004")
    snapshot = replace(
        _terminal(),
        control_evidence=replace(
            _control_snapshot(),
            fault_refs=(FaultRef(fault_id),),
            brain_reads=(
                BrainReadEvidence(
                    query_kind="memory_read",
                    requested_depth="deep",
                    effective_depth="shallow",
                    outcome="executed",
                    degraded=True,
                    queue_wait_ms=2,
                    duration_ms=9,
                    retryable=True,
                    fault_ref=FaultRef(fault_id),
                ),
            ),
        ),
    )
    wire = terminal_trace_wire(
        snapshot,
        agent_id="agent-1",
        session_id=None,
        user_id="user-1",
    )
    control_evidence = wire.get("control_evidence")
    assert control_evidence is not None
    assert control_evidence["brain_reads"] == [
        {
            "query_kind": "memory_read",
            "requested_depth": "deep",
            "effective_depth": "shallow",
            "outcome": "executed",
            "degraded": True,
            "queue_wait_ms": 2,
            "duration_ms": 9,
            "retryable": True,
            "fault_ref": str(fault_id),
        }
    ]


def test_terminal_wire_maps_closed_graph_first_evidence_to_v1() -> None:
    evidence = GraphFirstBrainReadEvidence(
        query_kind="graph_first",
        requested_depth="standard",
        effective_depth="standard",
        outcome="no_evidence",
        degraded=False,
        queue_wait_ms=0,
        duration_ms=3,
        retryable=False,
        retrieval_explanation=GraphFirstRetrievalExplanationWire(
            outcome="no_evidence",
            source="graph_then_vector",
            fallback="vector_once",
            matched_ref_count=0,
        ),
    )
    snapshot = replace(
        _terminal(),
        control_evidence=replace(_control_snapshot(), brain_reads=(evidence,)),
    )

    wire = terminal_trace_wire(snapshot, agent_id="agent-1", session_id=None, user_id="user-1")

    assert wire["schema_version"] == "contextunity.execution-trace/v1"
    control_evidence = wire.get("control_evidence")
    assert control_evidence is not None
    assert control_evidence["brain_reads"] == [
        {
            "query_kind": "graph_first",
            "requested_depth": "standard",
            "effective_depth": "standard",
            "outcome": "no_evidence",
            "degraded": False,
            "queue_wait_ms": 0,
            "duration_ms": 3,
            "retryable": False,
            "fault_ref": None,
            "retrieval_explanation": {
                "outcome": "no_evidence",
                "source": "graph_then_vector",
                "fallback": "vector_once",
                "matched_ref_count": 0,
            },
        }
    ]


async def _persist(snapshot: TerminalTraceSnapshot) -> None:
    metadata: ExecutionMetadata = {}
    await finalize_terminal_trace(
        tenant_id="tenant-1",
        params=ExecuteAgentPayload(
            agent_id="project:project-1:graph-1",
            input={},
        ),
        metadata=metadata,
        effective_user_id="user-1",
        graph_name="project:project-1:graph-1",
        terminal_snapshot=snapshot,
    )


@pytest.mark.asyncio
async def test_terminal_snapshot_uses_typed_finalization_wire(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _install_recording_brain_trace_client(monkeypatch)

    await _persist(_terminal())
    assert len(client.forwarded) == 1
    forwarded = client.forwarded[0]

    assert forwarded["schema_version"] == "contextunity.execution-trace/v1"
    assert forwarded["project_id"] == "project-1"
    assert forwarded.get("source_scope_path") == _terminal().identity.source_scope_path
    assert forwarded["graph_name"] == "project:project-1:graph-1"
    assert forwarded["graph_run_id"] == str(RUN_ID)
    assert forwarded["trace_id"] == str(TRACE_ID)
    assert forwarded.get("registration_hash") == "a" * 64
    assert forwarded.get("plan_id") == "plan-2"
    assert forwarded.get("plan_revision") == 2
    assert forwarded.get("parent_plan_id") == "plan-1"
    assert forwarded.get("parent_plan_revision") == 1
    assert forwarded.get("replan_ref") == "30000000-0000-4000-8000-000000000004"
    assert forwarded["terminal_status"] == "succeeded"
    assert forwarded["terminal_reason"] == "verified_success"
    assert forwarded["steps"] == []
    assert forwarded["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_micros": 0,
    }
    assert forwarded.get("control_evidence") == {
        "node_attempts": 1,
        "failed_node_attempts": 0,
        "model_attempts": 0,
        "failed_model_attempts": 0,
        "tool_attempts": 0,
        "failed_tool_attempts": 0,
        "graph_cycles": 1,
        "contribution_refs": [],
        "invalid_contribution_refs": [],
        "fault_refs": [],
        "effect_receipt_refs": [],
        "effect_receipts": [],
        "fan_in_refs": [],
        "graph_cycle_refs": [{"cycle_id": str(CYCLE_ID), "sequence": 0}],
        "chronos_decisions": [
            {
                "run_id": str(RUN_ID),
                "sequence": 0,
                "kind": "run_started",
                "elapsed_ms": 0,
                "deadline_ms": 1_000,
            },
            {
                "run_id": str(RUN_ID),
                "sequence": 1,
                "kind": "schedule_eligible",
                "elapsed_ms": 0,
                "deadline_ms": 1_000,
            },
        ],
        "brain_reads": [],
    }
    assert isinstance(forwarded["digest"], str)


@pytest.mark.asyncio
async def test_terminal_artifact_wire_preserves_bound_user_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invocation_id = UUID("40000000-0000-4000-8000-000000000004")
    attempt_id = UUID("50000000-0000-4000-8000-000000000005")
    artifact_identity = ExecutionTraceArtifactIdentity(
        tenant_id="tenant-1",
        project_id="project-1",
        user_id="artifact-user-1",
        trace_id=TRACE_ID,
        graph_run_id=RUN_ID,
        invocation_id=invocation_id,
        provider_attempt_id=attempt_id,
        artifact_kind="model_io",
    )
    artifact_ref = ExecutionTraceArtifactRef(
        artifact_id=UUID("60000000-0000-4000-8000-000000000006"),
        identity=artifact_identity,
        capture_state="captured",
        storage_state="hot",
        content_digest="hmac-sha256:" + "a" * 64,
        request_bytes=1,
        response_bytes=1,
    )

    client = _install_recording_brain_trace_client(monkeypatch)
    snapshot = replace(
        _terminal(),
        steps=(
            TraceStep(
                sequence=0,
                attempt_id=attempt_id,
                invocation_id=invocation_id,
                kind="model",
                name="test/model",
                status="succeeded",
                duration_ms=1,
                artifact_ref=artifact_ref,
            ),
        ),
    )

    await _persist(snapshot)

    assert len(client.forwarded) == 1
    forwarded = client.forwarded[0]
    step_wire = forwarded["steps"][0]
    assert "artifact_ref" in step_wire
    artifact_wire = step_wire["artifact_ref"]
    assert artifact_wire["identity"]["user_id"] == "artifact-user-1"


@pytest.mark.asyncio
async def test_mismatched_terminal_identity_is_rejected_before_brain_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def get_brain_client(tenant_id: str) -> object:
        nonlocal calls
        _ = tenant_id
        calls += 1
        return object()

    monkeypatch.setattr(brain_trace_tools, "get_brain_trace_client", get_brain_client)

    with pytest.raises(ValueError, match="identity does not match"):
        await _persist(_terminal(graph_id="project:project-1:other"))

    assert calls == 0


pytestmark = pytest.mark.ordinary

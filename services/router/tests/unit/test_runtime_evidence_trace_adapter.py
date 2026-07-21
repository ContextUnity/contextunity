"""Terminal snapshot adaptation into the existing Brain trace boundary."""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

import pytest
from contextunity.core.sdk.agentic_guidance import InvocationOrigin
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import TerminalTraceWire

from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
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
    log_execution_trace,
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

    guidance = wire["steps"][0]["guidance_evidence"]
    assert guidance["origin"] == "graph_llm_node"
    assert guidance["outcome"] == "applied_once"
    assert guidance["descriptor"] is not None
    assert guidance["descriptor"]["artifact_id"] == "core.agentic-ethos"
    forbidden = wire["steps"][1]["guidance_evidence"]
    assert forbidden["outcome"] == "not_applicable"
    assert forbidden["descriptor"] is None
    assert "Preserve the operator" not in repr(wire)


def test_terminal_wire_v6_carries_closed_final_verdict_without_q_instruction() -> None:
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

    assert wire["schema_version"] == "contextunity.execution-trace/v6"
    assert wire["final_verdict"]["attribution_candidates"] == [str(candidate)]
    assert "q_action" not in repr(wire["final_verdict"])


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
    assert wire["control_evidence"]["brain_reads"] == [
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


async def _persist(snapshot: TerminalTraceSnapshot) -> None:
    metadata: ExecutionMetadata = {}
    await log_execution_trace(
        auto_tracer=BrainAutoTracer(),
        result={},
        token=None,
        tenant_id="tenant-1",
        params=ExecuteAgentPayload(
            agent_id="project:project-1:graph-1",
            input={},
        ),
        metadata=metadata,
        effective_user_id="user-1",
        graph_name="project:project-1:graph-1",
        wall_ms=1,
        last_user_msg="",
        guard_result=None,
        execution_input={},
        terminal_snapshot=snapshot,
    )


@pytest.mark.asyncio
async def test_terminal_snapshot_uses_typed_finalization_wire(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forwarded: dict[str, object] = {}

    class FakeBrain:
        async def finalize_execution_trace(
            self, *, terminal_trace: TerminalTraceWire
        ) -> TraceFinalizationReceipt:
            forwarded.update(terminal_trace)
            return {
                "trace_id": str(TRACE_ID),
                "graph_run_id": str(RUN_ID),
                "digest": terminal_trace["digest"],
                "outcome": "created",
            }

    monkeypatch.setattr(brain_trace_tools, "_get_brain_client", lambda tenant_id: FakeBrain())

    await _persist(_terminal())

    assert forwarded["schema_version"] == "contextunity.execution-trace/v3"
    assert forwarded["project_id"] == "project-1"
    assert forwarded["graph_name"] == "project:project-1:graph-1"
    assert forwarded["graph_run_id"] == str(RUN_ID)
    assert forwarded["trace_id"] == str(TRACE_ID)
    assert forwarded["registration_hash"] == "a" * 64
    assert forwarded["plan_id"] == "plan-2"
    assert forwarded["plan_revision"] == 2
    assert forwarded["parent_plan_id"] == "plan-1"
    assert forwarded["parent_plan_revision"] == 1
    assert forwarded["replan_ref"] == "30000000-0000-4000-8000-000000000004"
    assert forwarded["terminal_status"] == "succeeded"
    assert forwarded["terminal_reason"] == "verified_success"
    assert forwarded["steps"] == []
    assert forwarded["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_micros": 0,
    }
    assert forwarded["control_evidence"] == {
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
async def test_mismatched_terminal_identity_is_rejected_before_brain_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def get_brain_client(tenant_id: str) -> object:
        nonlocal calls
        _ = tenant_id
        calls += 1
        return object()

    monkeypatch.setattr(brain_trace_tools, "_get_brain_client", get_brain_client)

    with pytest.raises(ValueError, match="identity does not match"):
        await _persist(_terminal(graph_id="project:project-1:other"))

    assert calls == 0


@pytest.mark.asyncio
async def test_explicit_gate_off_legacy_boundary_never_forwards_raw_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forwarded: dict[str, object] = {}

    async def capture(**kwargs: object) -> None:
        forwarded.update(kwargs)

    class FakeTraceTool:
        coroutine = staticmethod(capture)

    monkeypatch.setattr(brain_trace_tools, "log_execution_trace", FakeTraceTool())
    raw = "secret raw prompt and exception detail"

    await log_execution_trace(
        auto_tracer=BrainAutoTracer(),
        result={"answer": raw},
        token=None,
        tenant_id="tenant-1",
        params=ExecuteAgentPayload(agent_id="graph-1", input={}),
        metadata={},
        effective_user_id="user-1",
        graph_name="graph-1",
        wall_ms=1,
        last_user_msg=raw,
        guard_result=None,
        execution_input={"messages": [raw]},
        error="execution_error",
    )

    assert forwarded["user_query"] == ""
    assert forwarded["final_answer"] == ""
    assert forwarded["record_conversation"] is False
    assert raw not in repr(forwarded)

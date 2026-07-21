"""RouterCensor verdict evidence reaches the strict terminal Trace boundary."""

from __future__ import annotations

from uuid import UUID

from contextunity.brain.payloads.memory import LogTracePayload

from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    ReplanRequestEvidence,
    TerminalReason,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder
from contextunity.router.service.mixins.execution.execution_trace_finalization import (
    terminal_trace_wire,
)

RUN_ID = UUID("40000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("40000000-0000-4000-8000-000000000002")
VERDICT_ID = UUID("40000000-0000-4000-8000-000000000003")
NODE_ID = UUID("40000000-0000-4000-8000-000000000004")


def test_control_verdict_serializes_as_strict_trace_v5_step() -> None:
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=RUN_ID,
        trace_id=TRACE_ID,
        registration_hash=EvidenceHash("a" * 64),
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
    )
    recorder.record_node_start(NODE_ID, node_name="worker")
    recorder.record_node_end(NODE_ID, status="succeeded")
    recorder.record_control_verdict(
        VERDICT_ID,
        action="request_replan",
        reason="stagnation_low_q_repeated_fault",
        evidence_refs=(
            "policy:" + "b" * 64,
            "verifier:node:deterministic_verifier",
        ),
        replan_request=ReplanRequestEvidence(
            run_id=RUN_ID,
            reason="stagnation_low_q_repeated_fault",
            verifier_ref="node:deterministic_verifier",
            policy_digest=EvidenceHash("b" * 64),
            stalled_task_ids=("worker",),
        ),
    )
    snapshot = recorder.close(
        terminal_status="failed",
        terminal_reason=TerminalReason.REPLAN_REQUESTED,
    )

    assert len(snapshot.steps) == 2
    step = snapshot.steps[1]
    assert step.kind == "control"
    assert step.control_action == "request_replan"
    assert step.control_reason == "stagnation_low_q_repeated_fault"
    assert step.evidence_refs[0].startswith("policy:")

    wire = terminal_trace_wire(
        snapshot,
        agent_id="agent-1",
        session_id="session-1",
        user_id="user-1",
    )
    assert wire["schema_version"] == "contextunity.execution-trace/v5"
    assert wire["steps"][1]["control_action"] == "request_replan"
    assert wire["steps"][1]["control_reason"] == "stagnation_low_q_repeated_fault"
    assert wire["steps"][1]["replan_request"]["stalled_task_ids"] == ["worker"]
    parsed = LogTracePayload.model_validate({"terminal_trace": wire})
    assert parsed.terminal_trace.steps[1].kind == "control"

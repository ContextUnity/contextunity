"""Closed-contract tests for Router-owned in-memory run evidence."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from contextunity.router.modules.observability.run_evidence import (
    MAX_EVIDENCE_REFS,
    MAX_EVIDENCE_TOTAL,
    ContributionRef,
    ControlEvidenceSnapshot,
    CorrelationContext,
    EffectReceiptRef,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
    GraphCycle,
    TerminalReason,
    validate_evidence_total,
)
from contextunity.router.modules.observability.run_recorder import (
    MAX_RUN_ATTEMPTS,
    InMemoryRunRecorder,
    RunRecorder,
)
from contextunity.router.modules.observability.run_recorder_port import TerminalStatus
from contextunity.router.modules.observability.tool_effects import ToolEffectReceipt

RUN_ID = UUID("00000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("00000000-0000-4000-8000-000000000002")
CYCLE_ID = UUID("00000000-0000-4000-8000-000000000003")


def _identity() -> ExecutionIdentity:
    return ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=RUN_ID,
        trace_id=TRACE_ID,
        registration_hash=EvidenceHash("a" * 64),
    )


def _correlation() -> CorrelationContext:
    return CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID)


def test_typed_identity_and_recorder_use_named_port() -> None:
    identity = _identity()
    recorder = InMemoryRunRecorder(identity, _correlation())

    assert isinstance(recorder, RunRecorder)
    assert not hasattr(recorder, "emit")
    assert identity.registration_hash == EvidenceHash("a" * 64)


def test_control_snapshot_contains_only_bounded_typed_evidence() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    node_attempt = uuid4()
    model_attempt = uuid4()
    tool_attempt = uuid4()
    progress_hash = EvidenceHash("b" * 64)
    stagnation_hash = EvidenceHash("c" * 64)
    contribution_ref = ContributionRef(uuid4())
    invalid_contribution_ref = ContributionRef(uuid4())
    fault_ref = FaultRef(uuid4())
    effect_ref = EffectReceiptRef(uuid4())

    recorder.record_node_start(node_attempt, node_name="planner")
    recorder.record_node_end(node_attempt, status="failed")
    recorder.record_model_start(model_attempt, operation_name="plan")
    recorder.record_model_end(
        model_attempt,
        status="succeeded",
        input_tokens=10,
        output_tokens=4,
        cost_micros=25,
    )
    recorder.record_tool_start(tool_attempt, tool_name="search")
    recorder.record_tool_end(
        tool_attempt,
        status="succeeded",
        effect_receipt_ref=effect_ref,
    )
    recorder.record_graph_cycle(
        cycle_id=CYCLE_ID,
        progress_hash=progress_hash,
        stagnation_hash=stagnation_hash,
    )
    recorder.record_contribution(
        contribution_ref=contribution_ref,
        integrity_verified=True,
    )
    recorder.record_contribution(
        contribution_ref=invalid_contribution_ref,
        integrity_verified=False,
    )
    recorder.record_fault(fault_ref=fault_ref)

    snapshot = recorder.control_snapshot()

    assert snapshot == ControlEvidenceSnapshot(
        node_attempts=1,
        active_node_attempts=0,
        failed_node_attempts=1,
        model_attempts=1,
        active_model_attempts=0,
        failed_model_attempts=0,
        tool_attempts=1,
        active_tool_attempts=0,
        failed_tool_attempts=0,
        graph_cycles=1,
        input_tokens=10,
        output_tokens=4,
        cost_micros=25,
        progress_hashes=(progress_hash,),
        stagnation_hashes=(stagnation_hash,),
        contribution_refs=(contribution_ref,),
        invalid_contribution_refs=(invalid_contribution_ref,),
        fault_refs=(fault_ref,),
        effect_receipt_refs=(effect_ref,),
        graph_cycle_refs=(GraphCycle(cycle_id=CYCLE_ID, sequence=0),),
    )


def test_graph_cycle_identity_cannot_alias_a_node_attempt() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    recorder.record_node_start(CYCLE_ID, node_name="planner")

    with pytest.raises(ValueError):
        recorder.record_graph_cycle(cycle_id=CYCLE_ID)


def test_tool_receipt_is_idempotent_and_conflicts_fail_closed() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    receipt = ToolEffectReceipt(
        receipt_id=uuid4(),
        operation_id=uuid4(),
        idempotency_key=uuid4(),
        effect_state="committed",
        replay_safe=False,
        adapter_id="platform:worker_start",
        capability_id="worker:write",
        effect_or_result_hash="d" * 64,
    )

    recorder.record_tool_receipt(receipt)
    recorder.record_tool_receipt(receipt)
    snapshot = recorder.control_snapshot()
    assert snapshot.effect_receipts == (receipt,)
    assert snapshot.effect_receipt_refs == (EffectReceiptRef(receipt.receipt_id),)

    conflicting = ToolEffectReceipt(
        receipt_id=receipt.receipt_id,
        operation_id=receipt.operation_id,
        idempotency_key=receipt.idempotency_key,
        effect_state="unknown",
        replay_safe=False,
        adapter_id=receipt.adapter_id,
        capability_id=receipt.capability_id,
        effect_or_result_hash=receipt.effect_or_result_hash,
    )
    with pytest.raises(ValueError):
        recorder.record_tool_receipt(conflicting)


def test_attempt_lifecycle_rejects_invalid_order_and_cancel_closes_active_attempts() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    attempt_id = uuid4()

    with pytest.raises(ValueError):
        recorder.record_node_end(attempt_id, status="failed")

    recorder.record_node_start(attempt_id, node_name="planner")
    with pytest.raises(ValueError):
        recorder.record_node_start(attempt_id, node_name="planner")
    terminal = recorder.close(
        terminal_status="cancelled",
        terminal_reason=TerminalReason.CANCELLED,
    )

    assert terminal.control_evidence.active_node_attempts == 0
    assert terminal.control_evidence.failed_node_attempts == 1
    with pytest.raises(RuntimeError):
        recorder.record_node_end(attempt_id, status="cancelled")


def test_close_is_exactly_once_and_identical_duplicate_returns_snapshot() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    attempt_id = uuid4()
    recorder.record_node_start(attempt_id, node_name="planner")
    recorder.record_node_end(attempt_id, status="succeeded")

    first = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )
    duplicate = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )

    assert duplicate is first
    assert first.identity == _identity()
    assert first.correlation == _correlation()
    assert first.control_evidence.node_attempts == 1


def test_conflicting_duplicate_close_and_post_close_recording_are_rejected() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    _ = recorder.close(
        terminal_status="failed",
        terminal_reason=TerminalReason.FAILED,
    )

    with pytest.raises(ValueError):
        recorder.close(
            terminal_status="cancelled",
            terminal_reason=TerminalReason.CANCELLED,
        )
    with pytest.raises(RuntimeError):
        recorder.record_fault(fault_ref=FaultRef(uuid4()))


def test_cancellation_requires_a_closed_terminal_reason() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())

    terminal = recorder.close(
        terminal_status="cancelled",
        terminal_reason=TerminalReason.CANCELLED,
    )
    assert terminal.terminal_reason is TerminalReason.CANCELLED
    with pytest.raises(ValueError):
        TerminalReason("raw cancellation payload")


def test_identity_and_hashes_reject_raw_or_malformed_values() -> None:
    with pytest.raises(ValueError):
        ExecutionIdentity(
            tenant_id="raw tenant content with spaces",
            principal_id="user:1",
            project_id="project-1",
            graph_id="graph-1",
            run_id=RUN_ID,
            trace_id=TRACE_ID,
        )
    with pytest.raises(ValueError):
        EvidenceHash("not-a-digest")
    with pytest.raises(ValueError):
        CorrelationContext(run_id=UUID(int=0), trace_id=TRACE_ID)


def test_correlation_must_match_identity_and_numeric_evidence_is_bounded() -> None:
    with pytest.raises(ValueError):
        InMemoryRunRecorder(
            _identity(),
            CorrelationContext(run_id=uuid4(), trace_id=TRACE_ID),
        )

    recorder = InMemoryRunRecorder(_identity(), _correlation())
    attempt_id = uuid4()
    recorder.record_model_start(attempt_id, operation_name="plan")
    with pytest.raises(ValueError):
        recorder.record_model_end(
            attempt_id,
            status="failed",
            input_tokens=MAX_EVIDENCE_TOTAL + 1,
        )

    for malformed in (True, 1.5):
        with pytest.raises(ValueError):
            validate_evidence_total(malformed, field_name="tokens")


def test_evidence_reference_collections_are_bounded() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    for _ in range(MAX_EVIDENCE_REFS):
        recorder.record_fault(fault_ref=FaultRef(uuid4()))

    with pytest.raises(ValueError):
        recorder.record_fault(fault_ref=FaultRef(uuid4()))

    assert len(recorder.control_snapshot().fault_refs) == MAX_EVIDENCE_REFS


def test_snapshot_is_isolated_from_later_mutation() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    first = recorder.control_snapshot()

    recorder.record_fault(fault_ref=FaultRef(uuid4()))

    assert first.fault_refs == ()
    assert len(recorder.control_snapshot().fault_refs) == 1


def test_attempt_ids_are_non_nil_and_total_attempts_are_bounded() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    with pytest.raises(ValueError):
        recorder.record_node_start(UUID(int=0), node_name="planner")

    for _ in range(MAX_RUN_ATTEMPTS):
        recorder.record_node_start(uuid4(), node_name="planner")

    with pytest.raises(ValueError):
        recorder.record_node_start(uuid4(), node_name="planner")


@pytest.mark.parametrize(
    ("terminal_status", "terminal_reason"),
    [
        ("succeeded", TerminalReason.FAILED),
        ("failed", TerminalReason.VERIFIED_SUCCESS),
        ("cancelled", TerminalReason.VERIFIED_SUCCESS),
    ],
)
def test_terminal_status_and_reason_must_be_consistent(
    terminal_status: TerminalStatus,
    terminal_reason: TerminalReason,
) -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())

    with pytest.raises(ValueError):
        recorder.close(
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
        )


def test_model_failure_preserves_only_a_bounded_error_code() -> None:
    recorder = InMemoryRunRecorder(_identity(), _correlation())
    attempt_id = uuid4()
    recorder.record_model_start(attempt_id, operation_name="openai/test")
    recorder.record_model_end(
        attempt_id,
        status="failed",
        error_code="provider_timeout",
    )

    snapshot = recorder.close(
        terminal_status="failed",
        terminal_reason=TerminalReason.FAILED,
    )

    assert snapshot.steps[0].error_code == "provider_timeout"


pytestmark = pytest.mark.ordinary

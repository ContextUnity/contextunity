"""RouterCensor closed policy and effect-safety decision tests."""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

import pytest

from contextunity.router.cortex.router_censor import (
    CensorFaultEvidence,
    ControlAction,
    GraphRunControlPolicy,
    ReferenceIntegrity,
    ResolvedControlEvidence,
    RouterCensor,
    SynapseQEvidence,
)
from contextunity.router.modules.observability.run_evidence import (
    BrainReadEvidence,
    ChronosDecision,
    ControlEvidenceSnapshot,
    EffectReceiptRef,
    EvidenceHash,
    FaultRef,
    VerdictReason,
)
from contextunity.router.modules.observability.tool_effects import EffectState, ToolEffectReceipt

RUN_ID = UUID("40000000-0000-4000-8000-000000000001")
FAULT_ID = UUID("40000000-0000-4000-8000-000000000002")
SYNAPSE_ID = UUID("40000000-0000-4000-8000-000000000003")
RECEIPT_ID = UUID("40000000-0000-4000-8000-000000000004")
OPERATION_ID = UUID("40000000-0000-4000-8000-000000000005")
IDEMPOTENCY_KEY = UUID("40000000-0000-4000-8000-000000000006")
HASH_A = EvidenceHash("a" * 64)
HASH_B = EvidenceHash("b" * 64)

ALL_ACTIONS: frozenset[ControlAction] = frozenset(
    {
        "continue",
        "degrade",
        "retry",
        "request_replan",
        "abort_soft",
        "abort_hard",
        "request_human_review",
    }
)


def _policy(*, allowed_actions: frozenset[ControlAction] = ALL_ACTIONS) -> GraphRunControlPolicy:
    """Construct a closed, typed policy for RouterCensor.decide."""
    return GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=HASH_A,
        verifier_ref="node:deterministic_verifier",
        max_provider_attempts=4,
        max_node_attempts=8,
        max_graph_cycles=6,
        max_side_effect_attempts=3,
        max_input_tokens=10_000,
        max_output_tokens=5_000,
        max_cost_micros=2_000_000,
        max_wall_time_ms=60_000,
        stagnation_window=2,
        low_q_threshold=0.4,
        allowed_actions=allowed_actions,
    )


def _snapshot() -> ControlEvidenceSnapshot:
    """Construct a typed baseline evidence snapshot with remaining budget."""
    return ControlEvidenceSnapshot(
        node_attempts=2,
        active_node_attempts=0,
        failed_node_attempts=0,
        model_attempts=1,
        active_model_attempts=0,
        failed_model_attempts=0,
        tool_attempts=0,
        active_tool_attempts=0,
        failed_tool_attempts=0,
        graph_cycles=2,
        input_tokens=100,
        output_tokens=50,
        cost_micros=1_000,
        progress_hashes=(),
        stagnation_hashes=(),
        contribution_refs=(),
        invalid_contribution_refs=(),
        fault_refs=(),
        effect_receipt_refs=(),
    )


def _evidence(
    *,
    snapshot: ControlEvidenceSnapshot | None = None,
    faults: tuple[CensorFaultEvidence, ...] = (),
    synapses: tuple[SynapseQEvidence, ...] = (),
    reference_integrity: ReferenceIntegrity = "verified",
    failed_task_ids: tuple[str, ...] = (),
) -> ResolvedControlEvidence:
    """Construct the public, typed evidence accepted by the policy seam."""
    return ResolvedControlEvidence(
        run_id=RUN_ID,
        snapshot=_snapshot() if snapshot is None else snapshot,
        faults=faults,
        synapses=synapses,
        reference_integrity=reference_integrity,
        failed_task_ids=failed_task_ids,
    )


def _effect_receipt(*, state: EffectState, replay_safe: bool) -> ToolEffectReceipt:
    return ToolEffectReceipt(
        receipt_id=RECEIPT_ID,
        operation_id=OPERATION_ID,
        idempotency_key=IDEMPOTENCY_KEY,
        effect_state=state,
        replay_safe=replay_safe,
        adapter_id="adapter:test",
        capability_id="tool:test",
        effect_or_result_hash="c" * 64,
    )


def test_repeated_fault_and_low_q_request_replan_with_bounded_projection() -> None:
    fault_ref = FaultRef(FAULT_ID)
    snapshot = replace(
        _snapshot(),
        failed_node_attempts=2,
        stagnation_hashes=(HASH_B, HASH_B),
        fault_refs=(fault_ref,),
    )
    evidence = _evidence(
        snapshot=snapshot,
        faults=(
            CensorFaultEvidence(
                fault_ref=fault_ref,
                fault_class="agent_fault",
                retryable=False,
                recurrence_count=2,
            ),
        ),
        synapses=(SynapseQEvidence(synapse_id=SYNAPSE_ID, q_composite=0.2),),
        reference_integrity="verified",
    )

    verdict = RouterCensor().decide(_policy(), evidence)

    assert verdict.action == "request_replan"
    assert verdict.reason == "stagnation_low_q_repeated_fault"
    assert verdict.replan_request is not None
    assert verdict.replan_request.run_id == RUN_ID
    assert verdict.replan_request.remaining_node_attempts == 6
    assert verdict.replan_request.remaining_wall_time_ms == 60_000
    assert verdict.replan_request.fault_refs == (fault_ref,)
    assert verdict.replan_request.effect_receipt_refs == ()


def test_unknown_effect_routes_to_review_and_never_retries_or_replans() -> None:
    receipt = _effect_receipt(state="unknown", replay_safe=False)
    receipt_ref = EffectReceiptRef(receipt.receipt_id)
    snapshot = replace(
        _snapshot(),
        tool_attempts=1,
        effect_receipt_refs=(receipt_ref,),
        effect_receipts=(receipt,),
        stagnation_hashes=(HASH_B, HASH_B),
    )

    verdict = RouterCensor().decide(_policy(), _evidence(snapshot=snapshot))

    assert verdict.action == "request_human_review"
    assert verdict.reason == "effect_state_unknown"
    assert verdict.replan_request is None


def test_retryable_infra_fault_retries_only_with_replay_safe_not_started_receipt() -> None:
    fault_ref = FaultRef(FAULT_ID)
    receipt = _effect_receipt(state="not_started", replay_safe=True)
    snapshot = replace(
        _snapshot(),
        failed_node_attempts=1,
        tool_attempts=1,
        failed_tool_attempts=1,
        fault_refs=(fault_ref,),
        effect_receipt_refs=(EffectReceiptRef(receipt.receipt_id),),
        effect_receipts=(receipt,),
    )
    evidence = _evidence(
        snapshot=snapshot,
        faults=(
            CensorFaultEvidence(
                fault_ref=fault_ref,
                fault_class="infra_fault",
                retryable=True,
                recurrence_count=1,
                current_attempt=True,
            ),
        ),
        failed_task_ids=("worker",),
    )

    verdict = RouterCensor().decide(_policy(), evidence)

    assert verdict.action == "retry"
    assert verdict.reason == "retryable_infra_fault"


@pytest.mark.parametrize(
    ("integrity", "reason"),
    [
        ("missing", "evidence_missing"),
        ("mismatch", "reference_integrity_mismatch"),
        ("stale", "reference_integrity_stale"),
    ],
)
def test_reference_integrity_faults_abort_hard(
    integrity: ReferenceIntegrity,
    reason: VerdictReason,
) -> None:
    evidence = _evidence(
        reference_integrity=integrity,
    )

    verdict = RouterCensor().decide(_policy(), evidence)

    assert verdict.action == "abort_hard"
    assert verdict.reason == reason


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("model_attempts", 4, "provider_attempt_budget_exhausted"),
        ("node_attempts", 8, "node_attempt_budget_exhausted"),
        ("graph_cycles", 6, "graph_cycle_budget_exhausted"),
        ("tool_attempts", 3, "side_effect_budget_exhausted"),
        ("input_tokens", 10_000, "input_token_budget_exhausted"),
        ("output_tokens", 5_000, "output_token_budget_exhausted"),
        ("cost_micros", 2_000_000, "cost_budget_exhausted"),
        ("wall_time", 60_000, "wall_time_budget_exhausted"),
    ],
)
def test_distinct_budgets_abort_soft_without_max_retries_alias(
    field: str,
    value: int,
    reason: VerdictReason,
) -> None:
    if field == "model_attempts":
        snapshot = replace(_snapshot(), model_attempts=value)
    elif field == "node_attempts":
        snapshot = replace(_snapshot(), node_attempts=value)
    elif field == "graph_cycles":
        snapshot = replace(_snapshot(), graph_cycles=value)
    elif field == "tool_attempts":
        snapshot = replace(_snapshot(), tool_attempts=value)
    elif field == "input_tokens":
        snapshot = replace(_snapshot(), input_tokens=value)
    elif field == "output_tokens":
        snapshot = replace(_snapshot(), output_tokens=value)
    elif field == "wall_time":
        snapshot = replace(
            _snapshot(),
            chronos_decisions=(
                ChronosDecision(
                    run_id=RUN_ID,
                    sequence=1,
                    kind="deadline_expired",
                    elapsed_ms=value,
                    deadline_ms=value,
                ),
            ),
        )
    else:
        snapshot = replace(_snapshot(), cost_micros=value)
    verdict = RouterCensor().decide(_policy(), _evidence(snapshot=snapshot))
    assert verdict.action == "abort_soft"
    assert verdict.reason == reason


@pytest.mark.parametrize(
    ("state", "expected_action"),
    [("committed", "request_human_review"), ("compensated", "abort_soft")],
)
def test_stagnating_non_replayable_effects_never_continue(
    state: EffectState,
    expected_action: ControlAction,
) -> None:
    receipt = _effect_receipt(state=state, replay_safe=False)
    snapshot = replace(
        _snapshot(),
        tool_attempts=1,
        effect_receipt_refs=(EffectReceiptRef(receipt.receipt_id),),
        effect_receipts=(receipt,),
        stagnation_hashes=(HASH_B, HASH_B),
    )
    verdict = RouterCensor().decide(_policy(), _evidence(snapshot=snapshot))
    assert verdict.action == expected_action


def test_stagnation_without_low_q_or_recurring_fault_never_continues() -> None:
    snapshot = replace(_snapshot(), stagnation_hashes=(HASH_B, HASH_B))
    verdict = RouterCensor().decide(_policy(), _evidence(snapshot=snapshot))
    assert verdict.action == "abort_soft"
    assert verdict.reason == "stagnation_detected"


def test_retryable_failure_with_non_replayable_not_started_effect_requires_review() -> None:
    receipt = _effect_receipt(state="not_started", replay_safe=False)
    snapshot = replace(
        _snapshot(),
        node_attempts=1,
        failed_node_attempts=1,
        tool_attempts=1,
        effect_receipt_refs=(EffectReceiptRef(receipt.receipt_id),),
        effect_receipts=(receipt,),
    )
    verdict = RouterCensor().decide(
        _policy(),
        _evidence(
            snapshot=snapshot,
            faults=(
                CensorFaultEvidence(
                    fault_ref=FaultRef(UUID("20000000-0000-4000-8000-000000000099")),
                    fault_class="infra_fault",
                    retryable=True,
                    recurrence_count=1,
                    current_attempt=True,
                ),
            ),
            failed_task_ids=("worker",),
        ),
    )
    assert verdict.action == "request_human_review"
    assert verdict.reason == "replay_unsafe_effect_requires_review"


def test_prior_run_failure_and_sticky_fault_cannot_retry_current_success() -> None:
    fault_ref = FaultRef(UUID("20000000-0000-4000-8000-000000000098"))
    snapshot = replace(_snapshot(), node_attempts=2, failed_node_attempts=1)
    verdict = RouterCensor().decide(
        _policy(),
        _evidence(
            snapshot=snapshot,
            faults=(
                CensorFaultEvidence(
                    fault_ref=fault_ref,
                    fault_class="infra_fault",
                    retryable=True,
                    recurrence_count=1,
                    current_attempt=False,
                ),
            ),
            failed_task_ids=("other-worker",),
        ),
    )
    assert verdict.action == "continue"


def test_disallowed_action_falls_back_to_abort_hard_across_priority_cases() -> None:
    """Policy action admission cannot override integrity's fail-closed precedence."""
    unknown_effect = _effect_receipt(state="unknown", replay_safe=False)
    snapshot = replace(
        _snapshot(),
        tool_attempts=3,
        effect_receipt_refs=(EffectReceiptRef(unknown_effect.receipt_id),),
        effect_receipts=(unknown_effect,),
    )
    policy_cases: tuple[tuple[frozenset[ControlAction], ControlAction], ...] = (
        (frozenset({"abort_hard", "request_human_review"}), "request_human_review"),
        (frozenset({"abort_hard"}), "abort_hard"),
    )
    for allowed_actions, effect_action in policy_cases:
        priority_cases: tuple[tuple[ReferenceIntegrity, ControlAction, VerdictReason], ...] = (
            ("verified", effect_action, "effect_state_unknown"),
            ("missing", "abort_hard", "evidence_missing"),
        )
        for integrity, expected_action, expected_reason in priority_cases:
            verdict = RouterCensor().decide(
                _policy(allowed_actions=allowed_actions),
                _evidence(snapshot=snapshot, reference_integrity=integrity),
            )

            assert verdict.action == expected_action
            assert verdict.reason == expected_reason


def test_degraded_brain_read_selects_degrade_without_inventing_progress() -> None:
    fault_ref = FaultRef(FAULT_ID)
    brain_read = BrainReadEvidence(
        query_kind="synapse_query",
        requested_depth="deep",
        effective_depth="shallow",
        outcome="executed",
        degraded=True,
        queue_wait_ms=3,
        duration_ms=5,
        retryable=True,
        fault_ref=fault_ref,
    )
    snapshot = replace(_snapshot(), fault_refs=(fault_ref,), brain_reads=(brain_read,))

    verdict = RouterCensor().decide(_policy(), _evidence(snapshot=snapshot))

    assert verdict.action == "degrade"
    assert verdict.reason == "brain_read_degraded"
    assert verdict.replan_request is None


pytestmark = pytest.mark.ordinary

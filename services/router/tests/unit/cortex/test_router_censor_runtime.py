"""Request-scoped RouterCensor evidence, progress and action tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.udb import DebugCase, DebugCaseQuery, UdbComparisonKey

from contextunity.router.cortex.router_censor import (
    CensorFaultEvidence,
    GraphRunControlPolicy,
    ReferenceIntegrity,
    RouterCensorVerdict,
    SynapseQEvidence,
)
from contextunity.router.cortex.router_censor_runtime import (
    RouterCensorEvidenceReader,
    RouterCensorHardAbort,
    RouterCensorReplanRequested,
    RouterCensorRuntime,
)
from contextunity.router.modules.observability.run_evidence import (
    ChronosDecision,
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
    TerminalReason,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder

RUN_ID = UUID("40000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("40000000-0000-4000-8000-000000000002")
FAULT_ID = UUID("40000000-0000-4000-8000-000000000003")
SYNAPSE_ID = UUID("40000000-0000-4000-8000-000000000004")
OCCURRENCE_ID = UUID("40000000-0000-4000-8000-000000000005")


def _identity() -> ExecutionIdentity:
    return ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=RUN_ID,
        trace_id=TRACE_ID,
        registration_hash=EvidenceHash("a" * 64),
    )


def _token() -> ContextToken:
    return ContextToken(
        token_id="token-1",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
    )


def _policy(*, stagnation_window: int = 2) -> GraphRunControlPolicy:
    return GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=EvidenceHash("b" * 64),
        verifier_ref="node:deterministic_verifier",
        max_provider_attempts=8,
        max_node_attempts=16,
        max_graph_cycles=16,
        max_side_effect_attempts=8,
        max_input_tokens=10_000,
        max_output_tokens=10_000,
        max_cost_micros=1_000_000,
        max_wall_time_ms=60_000,
        stagnation_window=stagnation_window,
        low_q_threshold=0.4,
        allowed_actions=frozenset(
            {
                "continue",
                "degrade",
                "retry",
                "request_replan",
                "abort_soft",
                "abort_hard",
                "request_human_review",
            }
        ),
    )


class _RepeatedFaultReader(RouterCensorEvidenceReader):
    async def read(
        self,
        *,
        identity: ExecutionIdentity,
        token: ContextToken,
        current_fault_refs: tuple[FaultRef, ...],
        node_name: str,
        node_attempt_id: UUID | None = None,
    ) -> tuple[
        tuple[CensorFaultEvidence, ...],
        tuple[SynapseQEvidence, ...],
        ReferenceIntegrity,
    ]:
        _ = identity, token, current_fault_refs, node_name, node_attempt_id
        return (
            (
                CensorFaultEvidence(
                    fault_ref=FaultRef(FAULT_ID),
                    fault_class="agent_fault",
                    retryable=False,
                    recurrence_count=3,
                ),
            ),
            (SynapseQEvidence(synapse_id=SYNAPSE_ID, q_composite=0.2),),
            "verified",
        )


class _MissingReader(RouterCensorEvidenceReader):
    async def read(
        self,
        *,
        identity: ExecutionIdentity,
        token: ContextToken,
        current_fault_refs: tuple[FaultRef, ...],
        node_name: str,
        node_attempt_id: UUID | None = None,
    ) -> tuple[
        tuple[CensorFaultEvidence, ...],
        tuple[SynapseQEvidence, ...],
        ReferenceIntegrity,
    ]:
        _ = identity, token, current_fault_refs, node_name, node_attempt_id
        return (), (), "missing"


def _runtime(reader: RouterCensorEvidenceReader) -> tuple[RouterCensorRuntime, InMemoryRunRecorder]:
    identity = _identity()
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
    )
    return (
        RouterCensorRuntime(
            policy=_policy(),
            identity=identity,
            recorder=recorder,
            evidence_reader=reader,
        ),
        recorder,
    )


@pytest.mark.asyncio
async def test_runtime_requests_replan_after_bounded_repeated_stagnation() -> None:
    runtime, recorder = _runtime(_RepeatedFaultReader())
    state = {"__token__": _token()}

    first = await runtime.evaluate(state=state, node_name="worker", result={})
    second = await runtime.evaluate(state=state, node_name="worker", result={})
    third = await runtime.evaluate(state=state, node_name="worker", result={})

    assert first.action == "continue"
    assert first.replan_request is None
    assert second.action == "continue"
    assert second.replan_request is None
    assert third.action == "request_replan"
    assert third.replan_request is not None
    assert third.replan_request.stalled_task_ids == ("worker",)
    with pytest.raises(RouterCensorReplanRequested):
        runtime.enforce(third)
    snapshot = recorder.control_snapshot()
    assert snapshot.fault_refs == (FaultRef(FAULT_ID),)
    terminal = recorder.close(
        terminal_status="failed",
        terminal_reason=TerminalReason.REPLAN_REQUESTED,
    )
    assert [step.control_action for step in terminal.steps] == [
        "continue",
        "continue",
        "request_replan",
    ]


@pytest.mark.asyncio
async def test_replan_reports_remaining_not_configured_wall_time() -> None:
    runtime, recorder = _runtime(_RepeatedFaultReader())
    recorder.record_chronos_decision(
        ChronosDecision(
            run_id=RUN_ID,
            sequence=0,
            kind="schedule_eligible",
            elapsed_ms=75,
            deadline_ms=60_000,
        )
    )
    state = {"__token__": _token()}

    _ = await runtime.evaluate(state=state, node_name="worker", result={})
    _ = await runtime.evaluate(state=state, node_name="worker", result={})
    verdict = await runtime.evaluate(state=state, node_name="worker", result={})

    assert verdict.replan_request is not None
    assert verdict.replan_request.remaining_wall_time_ms == 59_925


@pytest.mark.asyncio
async def test_reserved_progress_from_non_verifier_fails_closed() -> None:
    runtime, _ = _runtime(_RepeatedFaultReader())
    verdict = await runtime.evaluate(
        state={"__token__": _token()},
        node_name="worker",
        result={
            "__control_progress__": {
                "schema_version": "contextunity.control-progress/v1",
                "verifier_ref": "node:deterministic_verifier",
                "progress_hash": "sha256:" + "c" * 64,
            }
        },
    )

    assert verdict.action == "abort_hard"
    with pytest.raises(RouterCensorHardAbort):
        runtime.enforce(verdict)


@pytest.mark.asyncio
async def test_degrade_state_is_request_scoped_across_tasks_and_reset_is_safe() -> None:
    runtime, _ = _runtime(_MissingReader())
    verdict = RouterCensorVerdict(action="degrade", reason="brain_read_degraded")

    await asyncio.create_task(asyncio.to_thread(runtime.enforce, verdict))

    assert runtime.effective_memory_depth == "shallow"
    runtime.reset()
    assert runtime.effective_memory_depth is None


@pytest.mark.asyncio
async def test_missing_external_evidence_fails_closed() -> None:
    runtime, _ = _runtime(_MissingReader())
    verdict = await runtime.evaluate(
        state={"__token__": _token()},
        node_name="worker",
        result={},
    )
    assert verdict.action == "abort_hard"
    assert verdict.reason == "evidence_missing"


def _debug_case(*, case_id: UUID = FAULT_ID, tenant_id: str = "tenant-1") -> DebugCase:
    now = datetime.now(UTC)
    comparison_key = UdbComparisonKey(
        tenant_id=tenant_id,
        operation_kind="model_invocation",
        subject_ref="model:test",
        capability_class="router:model-invocation",
    )
    return DebugCase(
        case_id=case_id,
        tenant_id=tenant_id,
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="d" * 64,
        fault_class="infra_fault",
        operation_kind="model_invocation",
        policy_version="contextunity.error-evidence/v1",
        comparison_key=comparison_key,
        state="open",
        fault_count=2,
        success_count=0,
        q_error=0.75,
        case_revision=1,
        first_occurred_at=now,
        last_occurred_at=now,
    )


class _FakeBrainClient:
    def __init__(
        self,
        *,
        cases: tuple[DebugCase, ...] = (),
        synapse_node_name: str = "worker",
    ) -> None:
        self.cases = cases
        self.synapse_node_name = synapse_node_name

    async def query_debug_cases(self, query: DebugCaseQuery) -> list[DebugCase]:
        assert query.limit == 8
        return list(self.cases)

    async def query_recurring_faults(self, query: DebugCaseQuery) -> list[DebugCase]:
        assert query.minimum_fault_count == 2
        return list(self.cases)

    async def query_synapses(
        self,
        *,
        tenant_id: str | None = None,
        action_type: str | None = None,
        agent_id: str | None = None,
        node_role: str | None = None,
        status: str | None = None,
        scope_path: str | None = None,
        min_q: float = 0.6,
        limit: int = 5,
    ) -> list[SynapseRecord]:
        _ = agent_id, node_role, status, scope_path
        assert tenant_id == "tenant-1"
        assert action_type == "node_execution"
        assert min_q == 0.0
        assert limit == 8
        return [
            SynapseRecord(
                id=str(SYNAPSE_ID),
                graph_name="project:project-1:graph-1",
                node_name=self.synapse_node_name,
                q_composite=0.25,
            )
        ]


@pytest.mark.asyncio
async def test_production_reader_rejects_cross_tenant_token_before_brain_access() -> None:
    token = ContextToken(
        token_id="token-2",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-2",),
    )
    with pytest.raises(SecurityError, match="cannot access execution tenant"):
        await RouterCensorEvidenceReader().read(
            identity=_identity(),
            token=token,
            current_fault_refs=(),
            node_name="worker",
        )


@pytest.mark.asyncio
async def test_production_reader_maps_malformed_synapse_to_integrity_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex.compiler.platform_tools.brain import client as client_module

    fake = _FakeBrainClient()

    async def _malformed_synapses(**kwargs: object) -> list[SynapseRecord]:
        _ = kwargs
        return [
            SynapseRecord(
                id=str(SYNAPSE_ID),
                graph_name="project:project-1:graph-1",
                node_name="worker",
                q_composite=2.0,
            )
        ]

    monkeypatch.setattr(fake, "query_synapses", _malformed_synapses)
    monkeypatch.setattr(client_module, "get_brain_client", lambda tenant_id, token: fake)

    faults, synapses, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(),
        node_name="worker",
    )

    assert faults == ()
    assert synapses == ()
    assert integrity == "mismatch"


@pytest.mark.asyncio
async def test_production_reader_uses_only_current_recorder_udb_case_refs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex.compiler.platform_tools.brain import client as client_module

    fake = _FakeBrainClient(cases=(_debug_case(),))
    monkeypatch.setattr(client_module, "get_brain_client", lambda tenant_id, token: fake)
    reader = RouterCensorEvidenceReader()

    foreign_faults, _, foreign_integrity = await reader.read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(),
        node_name="worker",
    )
    unresolved_faults, _, unresolved_integrity = await reader.read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(FaultRef(OCCURRENCE_ID),),
        node_name="worker",
    )
    current_faults, _, current_integrity = await reader.read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(FaultRef(OCCURRENCE_ID, case_ref_id=FAULT_ID),),
        node_name="worker",
    )
    current_attempt_id = UUID("40000000-0000-4000-8000-000000000006")
    attempt_faults, _, attempt_integrity = await reader.read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(
            FaultRef(
                OCCURRENCE_ID,
                case_ref_id=FAULT_ID,
                attempt_id=current_attempt_id,
            ),
        ),
        node_name="worker",
        node_attempt_id=current_attempt_id,
    )

    assert foreign_faults == ()
    assert foreign_integrity == "verified"
    assert unresolved_faults == ()
    assert unresolved_integrity == "missing"
    assert current_faults == (
        CensorFaultEvidence(
            fault_ref=FaultRef(OCCURRENCE_ID, case_ref_id=FAULT_ID),
            fault_class="infra_fault",
            retryable=True,
            recurrence_count=2,
            current_attempt=False,
        ),
    )
    assert current_integrity == "verified"
    assert attempt_integrity == "verified"
    assert attempt_faults[0].current_attempt is True


@pytest.mark.asyncio
async def test_production_reader_does_not_authorize_node_b_from_node_a_fault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex.compiler.platform_tools.brain import client as client_module

    fake = _FakeBrainClient(cases=(_debug_case(),))
    monkeypatch.setattr(client_module, "get_brain_client", lambda tenant_id, token: fake)
    node_a_attempt = UUID("40000000-0000-4000-8000-000000000006")
    node_b_attempt = UUID("40000000-0000-4000-8000-000000000007")
    faults, _, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(
            FaultRef(
                OCCURRENCE_ID,
                case_ref_id=FAULT_ID,
                attempt_id=node_a_attempt,
            ),
        ),
        node_name="worker-b",
        node_attempt_id=node_b_attempt,
    )

    assert integrity == "verified"
    assert len(faults) == 1
    assert faults[0].current_attempt is False


@pytest.mark.asyncio
async def test_production_reader_ignores_same_graph_different_node_synapse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex.compiler.platform_tools.brain import client as client_module

    fake = _FakeBrainClient(synapse_node_name="other-node")
    monkeypatch.setattr(client_module, "get_brain_client", lambda tenant_id, token: fake)

    _, synapses, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(),
        node_name="worker",
    )

    assert synapses == ()
    assert integrity == "verified"


@pytest.mark.asyncio
async def test_production_reader_uses_bounded_tenant_udb_and_synapse_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex.compiler.platform_tools.brain import client as client_module

    fake = _FakeBrainClient()
    monkeypatch.setattr(client_module, "get_brain_client", lambda tenant_id, token: fake)

    faults, synapses, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(),
        node_name="worker",
    )

    assert faults == ()
    assert synapses == (SynapseQEvidence(synapse_id=SYNAPSE_ID, q_composite=0.25),)
    assert integrity == "verified"

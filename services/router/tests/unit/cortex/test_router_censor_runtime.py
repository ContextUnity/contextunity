"""Public RouterCensor runtime control and evidence-port contracts."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.udb import DebugCase, UdbComparisonKey

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import TypeSafeConfig
from contextunity.router.cortex.router_censor import (
    CensorFaultEvidence,
    GraphRunControlPolicy,
    RouterCensorVerdict,
    SynapseQEvidence,
)
from contextunity.router.cortex.router_censor_runtime import (
    RouterCensorEvidenceReader,
    RouterCensorHardAbort,
    RouterCensorReplanRequested,
    RouterCensorRuntime,
)
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.runtime_gateway import (
    create_runtime_model_invocation_gateway,
)
from contextunity.router.modules.models.types import (
    ImagePart,
    ModelBudgetExceededError,
    ModelRequest,
    TextPart,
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

from .router_censor_runtime_test_support import (
    CensorEvidence,
    RecordingEvidenceReader,
    RouterCensorBrainClient,
    SynapseQuery,
    install_router_censor_brain_client,
)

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


def _state() -> GraphState:
    return require_graph_state({"__token__": _token()})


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


def _runtime(reader: RecordingEvidenceReader) -> tuple[RouterCensorRuntime, InMemoryRunRecorder]:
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


@pytest.mark.anyio
async def test_exhausted_graph_cost_rejects_provider_before_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A paid attempt cannot start after its GraphRun cost ceiling is spent."""
    from contextunity.router.modules.models.llm.jevai import JevAILLM
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    runtime, recorder = _runtime(RecordingEvidenceReader(CensorEvidence()))
    spent_attempt_id = uuid4()
    recorder.record_model_start(spent_attempt_id, operation_name="typesafe/jev-1.13.0")
    recorder.record_model_end(
        spent_attempt_id,
        status="succeeded",
        cost_micros=runtime.policy.max_cost_micros,
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_censor", lambda: runtime)
    model = model_registry.create_llm(
        "typesafe/jev-1.13.0",
        config=RouterConfig(typesafe=TypeSafeConfig(api_key="test-key")),
    )
    assert isinstance(model, JevAILLM)
    sent = False

    async def post(_body: bytes) -> bytes:
        nonlocal sent
        sent = True
        raise AssertionError("provider request sent after budget exhaustion")

    monkeypatch.setattr(model, "_post", post)
    with pytest.raises(ModelBudgetExceededError, match="GraphRun model budget exhausted"):
        await create_runtime_model_invocation_gateway().generate(
            model,
            ModelRequest(parts=[TextPart(text="bounded request")]),
            context=ModelInvocationContext.platform_classify(),
        )
    assert not sent


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("model_key", "model_request", "reason"),
    [
        (
            "typesafe/jev-unpriced",
            ModelRequest(parts=[TextPart(text="bounded request")]),
            "GraphRun model price unavailable",
        ),
        (
            "typesafe/jev-1.13.0",
            ModelRequest(parts=[ImagePart(mime="image/png", data_b64="aGVsbG8=")]),
            "GraphRun model input cannot be budgeted",
        ),
    ],
)
async def test_unbudgetable_graph_request_rejects_provider_before_http(
    monkeypatch: pytest.MonkeyPatch,
    model_key: str,
    model_request: ModelRequest,
    reason: str,
) -> None:
    """An unknown price or modality fails before the provider sends a request."""
    from contextunity.router.modules.models.llm.jevai import JevAILLM
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    runtime, _ = _runtime(RecordingEvidenceReader(CensorEvidence()))
    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_censor", lambda: runtime)
    model = model_registry.create_llm(
        model_key,
        config=RouterConfig(typesafe=TypeSafeConfig(api_key="test-key")),
    )
    assert isinstance(model, JevAILLM)
    sent = False

    async def post(_body: bytes) -> bytes:
        nonlocal sent
        sent = True
        raise AssertionError("provider request sent without a budget estimate")

    monkeypatch.setattr(model, "_post", post)
    with pytest.raises(ModelBudgetExceededError, match=reason):
        await create_runtime_model_invocation_gateway().generate(
            model,
            model_request,
            context=ModelInvocationContext.platform_classify(),
        )
    assert not sent


def _repeated_fault_evidence() -> CensorEvidence:
    return CensorEvidence(
        faults=(
            CensorFaultEvidence(
                fault_ref=FaultRef(FAULT_ID),
                fault_class="agent_fault",
                retryable=False,
                recurrence_count=3,
            ),
        ),
        synapses=(SynapseQEvidence(synapse_id=SYNAPSE_ID, q_composite=0.2),),
        integrity="verified",
    )


def _debug_case() -> DebugCase:
    now = datetime.now(UTC)
    return DebugCase(
        case_id=FAULT_ID,
        tenant_id="tenant-1",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="d" * 64,
        fault_class="infra_fault",
        operation_kind="model_invocation",
        policy_version="contextunity.error-evidence/v1",
        comparison_key=UdbComparisonKey(
            tenant_id="tenant-1",
            operation_kind="model_invocation",
            subject_ref="model:test",
            capability_class="router:model-invocation",
        ),
        state="open",
        fault_count=2,
        success_count=0,
        q_error=0.75,
        case_revision=1,
        first_occurred_at=now,
        last_occurred_at=now,
    )


@pytest.mark.asyncio
async def test_runtime_requests_replan_after_bounded_repeated_stagnation() -> None:
    runtime, recorder = _runtime(RecordingEvidenceReader(_repeated_fault_evidence()))
    state = _state()

    first = await runtime.evaluate(state=state, node_name="worker", result={})
    second = await runtime.evaluate(state=state, node_name="worker", result={})
    third = await runtime.evaluate(state=state, node_name="worker", result={})

    assert first.action == "continue"
    assert second.action == "continue"
    assert third.action == "request_replan"
    assert third.replan_request is not None
    assert third.replan_request.stalled_task_ids == ("worker",)
    with pytest.raises(RouterCensorReplanRequested):
        runtime.enforce(third)
    assert recorder.control_snapshot().fault_refs == (FaultRef(FAULT_ID),)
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
    runtime, recorder = _runtime(RecordingEvidenceReader(_repeated_fault_evidence()))
    recorder.record_chronos_decision(
        ChronosDecision(
            run_id=RUN_ID,
            sequence=0,
            kind="schedule_eligible",
            elapsed_ms=75,
            deadline_ms=60_000,
        )
    )
    state = _state()

    _ = await runtime.evaluate(state=state, node_name="worker", result={})
    _ = await runtime.evaluate(state=state, node_name="worker", result={})
    verdict = await runtime.evaluate(state=state, node_name="worker", result={})

    assert verdict.replan_request is not None
    assert verdict.replan_request.remaining_wall_time_ms == 59_925


@pytest.mark.asyncio
async def test_reserved_progress_from_non_verifier_fails_closed() -> None:
    runtime, _ = _runtime(RecordingEvidenceReader(_repeated_fault_evidence()))
    verdict = await runtime.evaluate(
        state=_state(),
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
    runtime, _ = _runtime(RecordingEvidenceReader(CensorEvidence(integrity="missing")))
    verdict = RouterCensorVerdict(action="degrade", reason="brain_read_degraded")

    await asyncio.create_task(asyncio.to_thread(runtime.enforce, verdict))

    assert runtime.effective_memory_depth == "shallow"
    runtime.reset()
    assert runtime.effective_memory_depth is None


@pytest.mark.asyncio
async def test_missing_external_evidence_fails_closed() -> None:
    runtime, _ = _runtime(RecordingEvidenceReader(CensorEvidence(integrity="missing")))
    verdict = await runtime.evaluate(
        state=_state(),
        node_name="worker",
        result={},
    )
    assert verdict.action == "abort_hard"
    assert verdict.reason == "evidence_missing"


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
    client = RouterCensorBrainClient(
        synapses=(
            SynapseRecord(
                id=str(SYNAPSE_ID),
                graph_name="project:project-1:graph-1",
                node_name="worker",
                q_composite=2.0,
            ),
        )
    )
    install_router_censor_brain_client(monkeypatch, client)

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
    client = RouterCensorBrainClient(cases=(_debug_case(),))
    install_router_censor_brain_client(monkeypatch, client)
    reader = RouterCensorEvidenceReader()
    attempt_id = UUID("40000000-0000-4000-8000-000000000006")

    no_refs, _, no_refs_integrity = await reader.read(
        identity=_identity(), token=_token(), current_fault_refs=(), node_name="worker"
    )
    unresolved, _, unresolved_integrity = await reader.read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(FaultRef(OCCURRENCE_ID),),
        node_name="worker",
    )
    current, _, current_integrity = await reader.read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(FaultRef(OCCURRENCE_ID, case_ref_id=FAULT_ID, attempt_id=attempt_id),),
        node_name="worker",
        node_attempt_id=attempt_id,
    )

    assert no_refs == ()
    assert no_refs_integrity == "verified"
    assert unresolved == ()
    assert unresolved_integrity == "missing"
    assert current_integrity == "verified"
    assert current == (
        CensorFaultEvidence(
            fault_ref=FaultRef(OCCURRENCE_ID, case_ref_id=FAULT_ID, attempt_id=attempt_id),
            fault_class="infra_fault",
            retryable=True,
            recurrence_count=2,
            current_attempt=True,
        ),
    )


@pytest.mark.asyncio
async def test_production_reader_does_not_authorize_node_b_from_node_a_fault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = RouterCensorBrainClient(cases=(_debug_case(),))
    install_router_censor_brain_client(monkeypatch, client)
    node_a_attempt = UUID("40000000-0000-4000-8000-000000000006")
    node_b_attempt = UUID("40000000-0000-4000-8000-000000000007")

    faults, _, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(),
        token=_token(),
        current_fault_refs=(
            FaultRef(OCCURRENCE_ID, case_ref_id=FAULT_ID, attempt_id=node_a_attempt),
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
    client = RouterCensorBrainClient(
        synapses=(
            SynapseRecord(
                id=str(SYNAPSE_ID),
                graph_name="project:project-1:graph-1",
                node_name="other-node",
                q_composite=0.25,
            ),
        )
    )
    install_router_censor_brain_client(monkeypatch, client)

    _, synapses, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(), token=_token(), current_fault_refs=(), node_name="worker"
    )

    assert synapses == ()
    assert integrity == "verified"


@pytest.mark.asyncio
async def test_production_reader_uses_bounded_tenant_udb_and_synapse_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = RouterCensorBrainClient(
        synapses=(
            SynapseRecord(
                id=str(SYNAPSE_ID),
                graph_name="project:project-1:graph-1",
                node_name="worker",
                q_composite=0.25,
            ),
        )
    )
    install_router_censor_brain_client(monkeypatch, client)

    faults, synapses, integrity = await RouterCensorEvidenceReader().read(
        identity=_identity(), token=_token(), current_fault_refs=(), node_name="worker"
    )

    assert faults == ()
    assert synapses == (SynapseQEvidence(synapse_id=SYNAPSE_ID, q_composite=0.25),)
    assert integrity == "verified"
    assert client.debug_case_queries[0].state == "open"
    assert client.debug_case_queries[0].limit == 8
    assert client.recurring_fault_queries[0].state == "open"
    assert client.recurring_fault_queries[0].minimum_fault_count == 2
    assert client.recurring_fault_queries[0].limit == 8
    assert client.synapse_queries == [
        SynapseQuery(tenant_id="tenant-1", action_type="node_execution", min_q=0.0, limit=8)
    ]


@pytest.mark.asyncio
async def test_runtime_fails_closed_on_malformed_evidence_integrity() -> None:
    runtime, _ = _runtime(RecordingEvidenceReader(CensorEvidence(integrity="mismatch")))

    verdict = await runtime.evaluate(state=_state(), node_name="worker", result={})

    assert verdict.action == "abort_hard"
    assert verdict.reason == "reference_integrity_mismatch"


@pytest.mark.asyncio
async def test_runtime_passes_only_current_recorder_fault_refs_to_evidence_port() -> None:
    reader = RecordingEvidenceReader(_repeated_fault_evidence())
    runtime, _ = _runtime(reader)

    _ = await runtime.evaluate(state=_state(), node_name="worker", result={})
    _ = await runtime.evaluate(state=_state(), node_name="worker", result={})

    assert reader.reads[0].current_fault_refs == ()
    assert reader.reads[1].current_fault_refs == (FaultRef(FAULT_ID),)


@pytest.mark.asyncio
async def test_runtime_keeps_node_attempt_identity_isolated_at_evidence_port() -> None:
    reader = RecordingEvidenceReader(_repeated_fault_evidence())
    runtime, _ = _runtime(reader)
    node_a_attempt = UUID("40000000-0000-4000-8000-000000000006")
    node_b_attempt = UUID("40000000-0000-4000-8000-000000000007")

    _ = await runtime.evaluate(
        state=_state(),
        node_name="worker-a",
        result={},
        node_attempt_id=node_a_attempt,
    )
    _ = await runtime.evaluate(
        state=_state(),
        node_name="worker-b",
        result={},
        node_attempt_id=node_b_attempt,
    )

    assert [(read.node_name, read.node_attempt_id) for read in reader.reads] == [
        ("worker-a", node_a_attempt),
        ("worker-b", node_b_attempt),
    ]


@pytest.mark.asyncio
async def test_runtime_scopes_bounded_evidence_port_to_execution_tenant() -> None:
    reader = RecordingEvidenceReader(
        CensorEvidence(synapses=(SynapseQEvidence(synapse_id=SYNAPSE_ID, q_composite=0.25),))
    )
    runtime, _ = _runtime(reader)

    verdict = await runtime.evaluate(state=_state(), node_name="worker", result={})

    assert verdict.action == "continue"
    assert len(reader.reads) == 1
    assert reader.reads[0].tenant_id == "tenant-1"
    assert reader.reads[0].current_fault_refs == ()
    assert reader.reads[0].node_name == "worker"
    assert reader.reads[0].node_attempt_id is None


pytestmark = pytest.mark.ordinary

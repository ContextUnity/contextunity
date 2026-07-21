"""Token lifecycle, recording, defaults, and PII provenance tests."""

from uuid import UUID

import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.core.context import (
    get_accumulated_provenance,
    get_current_access_token,
)
from contextunity.router.cortex.node_observation import NodeExecutionObservation
from contextunity.router.cortex.router_censor import GraphRunControlPolicy
from contextunity.router.cortex.router_censor_runtime import (
    RouterCensorEvidenceReader,
    RouterCensorRuntime,
)
from contextunity.router.cortex.router_chronos import (
    RouterChronos,
    RouterChronosCycleBudgetExceeded,
)
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    TerminalReason,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder

from .secure_node_test_support import (
    _enable_post_node_recording,
    _set_token,
    _sync_node,
    _tenant_scope_default,
    root_token,
)

__all__ = [
    "_enable_post_node_recording",
    "_set_token",
    "_tenant_scope_default",
    "root_token",
]

# ── Task-DAG secured lifecycle ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_task_dag_secure_nodes_admit_unique_supersteps_and_correlate_attempts(
    _set_token,
    monkeypatch,
):
    """A cyclic re-entry consumes a new superstep, not a root callback artifact."""
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    run_id = UUID("00000000-0000-4000-8000-000000000101")
    identity = ExecutionIdentity(
        tenant_id="default",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=run_id,
        trace_id=UUID("00000000-0000-4000-8000-000000000102"),
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=run_id, trace_id=identity.trace_id),
    )
    chronos = RouterChronos(
        run_id=run_id,
        max_wall_time_seconds=60,
        max_node_attempts=3,
        max_graph_cycles=1,
        recorder=recorder,
    )
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_chronos", lambda: chronos)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(
        runtime_evidence_setup, "get_active_runtime_evidence_identity", lambda: identity
    )
    captured_attempt_ids: list[UUID | None] = []

    async def _capture_contribution(*, attempt_id: UUID | None, **kwargs: object) -> object:
        captured_attempt_ids.append(attempt_id)
        return kwargs["update"]

    monkeypatch.setattr(
        "contextunity.router.cortex.task_dag_runtime.append_fanout_contribution",
        _capture_contribution,
    )
    secure = make_secure_node("cycle-node", _sync_node, requires_llm=False)

    await secure({"tenant_id": "default", "metadata": {}}, {"metadata": {"langgraph_step": 0}})
    await secure({"tenant_id": "default", "metadata": {}}, {"metadata": {"langgraph_step": 0}})
    with pytest.raises(RouterChronosCycleBudgetExceeded):
        await secure(
            {"tenant_id": "default", "metadata": {}},
            {"metadata": {"langgraph_step": 1}},
        )

    snapshot = recorder.control_snapshot()
    assert snapshot.node_attempts == 2
    assert snapshot.active_node_attempts == 0
    assert all(attempt_id is not None for attempt_id in captured_attempt_ids)
    assert len(set(captured_attempt_ids)) == 2
    assert snapshot.graph_cycles == 1
    assert snapshot.graph_cycle_refs[0].cycle_id != run_id


@pytest.mark.asyncio
async def test_secured_node_calls_live_router_censor_and_records_control_step(
    _set_token,
    monkeypatch,
):
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    run_id = UUID("00000000-0000-4000-8000-000000000111")
    identity = ExecutionIdentity(
        tenant_id="default",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=run_id,
        trace_id=UUID("00000000-0000-4000-8000-000000000112"),
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=run_id, trace_id=identity.trace_id),
    )
    chronos = RouterChronos(
        run_id=run_id,
        max_wall_time_seconds=60,
        max_node_attempts=3,
        max_graph_cycles=2,
        recorder=recorder,
    )
    policy = GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=EvidenceHash("a" * 64),
        verifier_ref="node:verifier",
        max_provider_attempts=8,
        max_node_attempts=3,
        max_graph_cycles=2,
        max_side_effect_attempts=3,
        max_input_tokens=1_000,
        max_output_tokens=1_000,
        max_cost_micros=1_000_000,
        max_wall_time_ms=60_000,
        stagnation_window=2,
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
    censor = RouterCensorRuntime(
        policy=policy,
        identity=identity,
        recorder=recorder,
        evidence_reader=RouterCensorEvidenceReader(),
    )

    async def _no_external_evidence(**kwargs: object):
        _ = kwargs
        return (), (), "verified"

    monkeypatch.setattr(censor.evidence_reader, "read", _no_external_evidence)
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_chronos", lambda: chronos)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_censor", lambda: censor)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(
        runtime_evidence_setup, "get_active_runtime_evidence_identity", lambda: identity
    )

    secure = make_secure_node("worker", _sync_node, requires_llm=False)
    result = await secure(
        {"tenant_id": "default", "metadata": {}},
        {"metadata": {"langgraph_step": 0}},
    )

    assert result["result"] == "ok"
    snapshot = recorder.control_snapshot()
    assert snapshot.node_attempts == 1
    assert snapshot.active_node_attempts == 0
    terminal = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )
    assert [step.kind for step in terminal.steps] == ["node", "control"]
    assert terminal.steps[-1].control_action == "continue"


# ── 10. Token Restored After Execution ────────────────────────────────────


@pytest.mark.asyncio
async def test_token_restored_after_execution(_set_token, root_token):
    """After node execution, the original root token is restored in context."""
    secure = make_secure_node("restore_test", _sync_node, requires_llm=False)

    await secure({"state": "init"}, {})

    # After execution, current token must be the root again
    current = get_current_access_token()
    assert current is not None
    assert current.token_id == root_token.token_id


@pytest.mark.asyncio
async def test_token_restored_even_on_error(_set_token, root_token):
    """Token is restored even when the inner node raises an exception."""

    def _failing_node(state, config):
        raise RuntimeError("boom")

    secure = make_secure_node("crash_test", _failing_node, requires_llm=False)

    with pytest.raises(RuntimeError):
        await secure({"state": "init"}, {})

    current = get_current_access_token()
    assert current is not None
    assert current.token_id == root_token.token_id


@pytest.mark.asyncio
async def test_post_node_recording_captures_success(
    _set_token,
    _enable_post_node_recording,
    monkeypatch,
):
    recorded: list[tuple[NodeExecutionObservation, ContextToken]] = []

    async def _capture(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        recorded.append((observation, access_token))

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _capture,
    )
    secure = make_secure_node(
        "worker_node",
        _sync_node,
        {"config": {"node_role": "worker"}},
        requires_llm=False,
    )

    result = await secure(
        {
            "tenant_id": "default",
            "trace_id": "run-1",
            "metadata": {"agent_id": "agent-1", "graph_name": "support_graph"},
        },
        {},
    )

    assert result["result"] == "ok"
    observation, token = recorded[0]
    assert token.allowed_tenants == ("default",)
    assert observation["tenant_id"] == "default"
    assert observation["agent_id"] == "agent-1"
    assert observation["graph_name"] == "support_graph"
    assert observation["graph_run_id"] == "run-1"
    assert observation["node_name"] == "worker_node"
    assert observation["node_role"] == "worker"
    assert observation["action_type"] == "node_execution"
    assert observation["action_data"]["success"] is True
    assert observation["fault_class"] is None
    assert observation["metadata"]["source"] == "router.secure_node"


@pytest.mark.asyncio
async def test_post_node_recording_captures_failure_without_masking_exception(
    _set_token,
    _enable_post_node_recording,
    monkeypatch,
):
    recorded: list[NodeExecutionObservation] = []

    def _failing_node(state: dict, config: dict) -> dict:
        raise ValueError("bad tool output")

    async def _capture(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        recorded.append(observation)

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _capture,
    )
    secure = make_secure_node("worker_node", _failing_node, requires_llm=False)

    with pytest.raises(ValueError, match="bad tool output"):
        await secure({"tenant_id": "default", "metadata": {}}, {})

    observation = recorded[0]
    assert observation["action_data"]["success"] is False
    assert observation["action_data"]["error_type"] == "ValueError"
    assert observation["fault_class"] == "agent_fault"


@pytest.mark.asyncio
async def test_post_node_recording_failure_does_not_mask_node_result(
    _set_token,
    _enable_post_node_recording,
    monkeypatch,
):
    async def _broken_recorder(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        raise RuntimeError("brain unavailable")

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _broken_recorder,
    )
    secure = make_secure_node("worker_node", _sync_node, requires_llm=False)

    result = await secure({"tenant_id": "default", "metadata": {}}, {})

    assert result["result"] == "ok"


# ── 11. Default Parameter Mutation Killers ────────────────────────────────


@pytest.mark.asyncio
async def test_default_requires_llm_grants_shield_scopes(_set_token):
    """Default requires_llm=True (no explicit kwarg) grants shield:secrets:read when secret_ref is provided.

    Kills mutant: requires_llm: bool = True → False.
    """
    secure = make_secure_node(
        "default_llm_node",
        _sync_node,
        {"model_secret_ref": "some-key"},
        # NOTE: requires_llm NOT passed — uses default True
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("shield:secrets:read"), (
        "Default requires_llm=True must grant shield scopes when model_secret_ref is set"
    )


@pytest.mark.asyncio
async def test_default_pass_through_false_does_attenuation(_set_token, root_token):
    """Default pass_through_token=False (no explicit kwarg) does capability stripping.

    Kills mutant: pass_through_token: bool = False → True.
    """
    secure = make_secure_node(
        "stripped_node",
        _sync_node,
        requires_llm=False,
        service_scopes=["brain:search"],
        # NOTE: pass_through_token NOT passed — uses default False
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    # Attenuated token should have ONLY brain:search, not the full root set
    assert captured.has_permission("brain:search")
    assert not captured.has_permission("router:execute"), (
        "Default pass_through=False must strip permissions not requested by node"
    )


# ── 12. Provenance Flag Inversion ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_provenance_privacy_pii_applied(_set_token):
    """privacy:pii_applied provenance recorded when PII masking is active.

    PII masking is always-on by default in Router privacy.
    """
    from unittest.mock import patch

    secure = make_secure_node(
        "pii_prov_node",
        _sync_node,
        {"pii_masking": True},
        requires_llm=False,
    )

    state = {
        "state": "init",
        "metadata": {"project_config": {}},
    }

    with (
        patch("contextunity.router.cortex.secure_node.dispatch_custom_event"),
        patch("contextunity.router.cortex.utils.pii.PiiSession._create_anonymizer"),
    ):
        await secure(state, {})

    history = get_accumulated_provenance()
    assert "privacy:pii_applied" in history, (
        "PII provenance must always be recorded when pii_masking=True"
    )


@pytest.mark.asyncio
async def test_provenance_no_pii_when_explicitly_disabled(_set_token):
    """privacy:pii_applied NOT recorded when pii_masking explicitly False."""
    secure = make_secure_node(
        "no_pii_prov",
        _sync_node,
        {"pii_masking": False},
        requires_llm=False,
    )

    state = {
        "state": "init",
        "metadata": {"project_config": {}},
    }

    await secure(state, {})

    history = get_accumulated_provenance()
    assert "privacy:pii_applied" not in history, (
        "PII provenance must NOT appear when pii_masking is explicitly disabled"
    )

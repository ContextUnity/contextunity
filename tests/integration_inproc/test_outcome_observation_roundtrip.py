"""Real SDK → gRPC auth → strict Trace/Outcome → SQLite learning roundtrip."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.config import get_core_config
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.payload import copy_wire_payload, get_float, get_json_dict, get_str
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.router.cortex.router_censor import GraphRunControlPolicy
from contextunity.router.cortex.router_censor_runtime import RouterCensorRuntime
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    FinalVerdict,
    TerminalReason,
    TerminalTraceSnapshot,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.service.mixins.execution.execution_trace_finalization import (
    terminal_trace_wire,
)

pytestmark = pytest.mark.inproc


def _bind_inproc_brain(brain_grpc_addr: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def brain_client(tenant_id: str, access_token: ContextToken) -> BrainClient:
        return BrainClient(host=brain_grpc_addr, token=access_token, tenant_id=tenant_id)

    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.brain.client.get_brain_client",
        brain_client,
    )


def _evidence_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=("memory:read", "trace:read", "trace:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )


def _censor_state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant-a",
        "session_id": "session-1",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "__token__": token,
    }


def _final_verdict(snapshot: TerminalTraceSnapshot, censor: RouterCensorRuntime) -> FinalVerdict:
    control = snapshot.control_evidence
    refs = (
        f"policy:{censor.policy.policy_digest.value}",
        f"verifier:{censor.policy.verifier_ref}",
        *(f"progress:{item.value}" for item in control.progress_hashes),
    )
    material = {
        "trace_id": str(snapshot.identity.trace_id),
        "graph_run_id": str(snapshot.identity.run_id),
        "terminal_status": snapshot.terminal_status,
        "terminal_reason": snapshot.terminal_reason.value,
        "verifier_ref": censor.policy.verifier_ref,
        "verifier_evidence_refs": refs,
        "fault_class": censor.final_fault_class,
        "attribution_candidates": [str(item) for item in censor.attribution_candidates],
        "node_attempts": control.node_attempts,
        "model_attempts": control.model_attempts,
        "tool_attempts": control.tool_attempts,
        "input_tokens": control.input_tokens,
        "output_tokens": control.output_tokens,
        "cost_micros": control.cost_micros,
        "duration_ms": snapshot.duration_ms,
    }
    digest = hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return FinalVerdict(
        verdict_digest=EvidenceHash(digest),
        terminal_status=snapshot.terminal_status,
        terminal_reason=snapshot.terminal_reason,
        verifier_ref=censor.policy.verifier_ref,
        verifier_evidence_refs=refs,
        fault_class=censor.final_fault_class,
        attribution_candidates=censor.attribution_candidates,
        node_attempts=control.node_attempts,
        model_attempts=control.model_attempts,
        tool_attempts=control.tool_attempts,
        input_tokens=control.input_tokens,
        output_tokens=control.output_tokens,
        cost_micros=control.cost_micros,
        duration_ms=snapshot.duration_ms,
    )


async def _assert_outcome_roundtrip(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    trace_token: ContextToken,
    admin_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[str, str, str]:
    from contextunity.brain.core.config import get_core_config as get_brain_config

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    monkeypatch.setattr(get_brain_config().udb, "enabled", True)
    _bind_inproc_brain(brain_grpc_addr, monkeypatch)
    run_id = str(uuid4())
    trace_id = str(uuid4())
    memory = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    attributed = await memory.record_synapse(
        agent_id="worker-a",
        action_type="node_execution",
        graph_name="project:p:g",
        graph_run_id=run_id,
        node_id="verifier",
        node_name="verifier",
        node_role="worker",
        q_action=0.5,
        q_hypothesis=0.5,
        q_relevance=0.5,
    )
    unrelated = await memory.record_synapse(
        agent_id="worker-b",
        action_type="node_execution",
        graph_name="project:p:g",
        graph_run_id=run_id,
        node_id="worker-b",
        node_name="worker-b",
        node_role="worker",
        q_action=0.5,
        q_hypothesis=0.5,
        q_relevance=0.5,
    )

    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="router",
        project_id="test-project",
        graph_id="project:p:g",
        run_id=UUID(run_id),
        trace_id=UUID(trace_id),
    )
    recorder = RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=UUID(run_id), trace_id=UUID(trace_id)),
    )
    policy = GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=EvidenceHash("c" * 64),
        verifier_ref="node:verifier",
        max_provider_attempts=4,
        max_node_attempts=4,
        max_graph_cycles=4,
        max_side_effect_attempts=4,
        max_input_tokens=10_000,
        max_output_tokens=10_000,
        max_cost_micros=1_000_000,
        max_wall_time_ms=60_000,
        stagnation_window=3,
        low_q_threshold=0.2,
        allowed_actions=frozenset({"continue", "abort_hard"}),
    )
    censor = RouterCensorRuntime(policy=policy, identity=identity, recorder=recorder)
    progress: StateUpdate = {
        "__control_progress__": {
            "schema_version": "contextunity.control-progress/v1",
            "verifier_ref": "node:verifier",
            "progress_hash": "d" * 64,
        }
    }
    verdict = await censor.evaluate(
        state=_censor_state(_evidence_token()),
        node_name="verifier",
        result=progress,
    )
    assert verdict.action == "continue"
    assert censor.attribution_candidates == (UUID(get_str(attributed, "id")),)
    snapshot = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
        duration_ms=2,
        provenance=("router:secured-execution",),
        security_flags=("auth:verified",),
    )
    snapshot = replace(snapshot, final_verdict=_final_verdict(snapshot, censor))
    content = terminal_trace_wire(snapshot, agent_id="router", session_id=None, user_id=None)
    assert snapshot.final_verdict is not None
    verdict_digest = snapshot.final_verdict.verdict_digest.value
    trace_writer = BrainClient(host=brain_grpc_addr, token=trace_token, tenant_id="tenant-a")
    admin = BrainClient(host=brain_grpc_addr, token=admin_token, tenant_id="tenant-a")
    await trace_writer.finalize_execution_trace(terminal_trace=content)

    observed_at = datetime.now(timezone.utc)

    async def report_once() -> ContextUnitPayload:
        result = await admin.report_outcome_observation(
            trace_id=trace_id,
            graph_run_id=run_id,
            verdict_digest=verdict_digest,
            observation_kind="verified_success",
            source_ref="review:operator",
            occurred_at=observed_at,
            idempotency_key="operator-review-success",
        )
        return copy_wire_payload(result)

    first, replay = await asyncio.gather(report_once(), report_once())

    assert sorted((get_str(first, "decision"), get_str(replay, "decision"))) == [
        "applied",
        "duplicate",
    ]
    rows = await memory.query_synapses(min_q=0.0)
    by_id: dict[str, SynapseRecord] = {get_str(row, "id"): row for row in rows}
    attributed_id = get_str(attributed, "id")
    unrelated_id = get_str(unrelated, "id")
    assert get_float(by_id[attributed_id], "q_action") > 0.5
    assert get_float(by_id[unrelated_id], "q_action") == 0.5
    processed = get_json_dict(by_id[attributed_id], "metadata").get("processed_reward_events")
    assert processed in (None, [])

    with pytest.raises(PlatformServiceError):
        await memory.report_outcome_observation(
            trace_id=trace_id,
            graph_run_id=run_id,
            verdict_digest=verdict_digest,
            observation_kind="verified_success",
            source_ref="review:unauthorized",
            occurred_at=datetime.now(timezone.utc),
            idempotency_key="unauthorized",
        )

    await memory.close()
    await trace_writer.close()
    await admin.close()
    return trace_id, run_id, verdict_digest


@pytest.mark.asyncio
async def test_report_outcome_observation_roundtrip_updates_only_attributed_synapse_once(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    trace_token: ContextToken,
    admin_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_outcome_roundtrip(brain_grpc_addr, memory_token, trace_token, admin_token, monkeypatch)


@pytest.mark.asyncio
async def test_report_outcome_observation_live_postgres_transaction_and_rls(
    brain_grpc_addr_postgres: str,
    memory_token: ContextToken,
    trace_token: ContextToken,
    admin_token: ContextToken,
    admin_token_other_tenant: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trace_id, run_id, verdict_digest = await _assert_outcome_roundtrip(
        brain_grpc_addr_postgres, memory_token, trace_token, admin_token, monkeypatch
    )
    foreign_admin = BrainClient(
        host=brain_grpc_addr_postgres,
        token=admin_token_other_tenant,
        tenant_id="tenant-b",
    )
    try:
        with pytest.raises(PlatformServiceError, match="not found"):
            await foreign_admin.report_outcome_observation(
                trace_id=trace_id,
                graph_run_id=run_id,
                verdict_digest=verdict_digest,
                observation_kind="verified_success",
                source_ref="review:cross-tenant",
                occurred_at=datetime.now(timezone.utc),
                idempotency_key="cross-tenant",
            )
    finally:
        await foreign_admin.close()


@pytest.mark.asyncio
async def test_report_outcome_observation_gate_off_fails_before_storage(
    brain_grpc_addr: str,
    admin_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config import get_core_config as get_brain_config

    monkeypatch.setattr(get_brain_config().synapses, "outcome_resolver_enabled", False)
    client = BrainClient(host=brain_grpc_addr, token=admin_token, tenant_id="tenant-a")
    try:
        with pytest.raises(PlatformServiceError, match="disabled"):
            await client.report_outcome_observation(
                trace_id=str(uuid4()),
                graph_run_id=str(uuid4()),
                verdict_digest="a" * 64,
                observation_kind="neutral",
                source_ref="review:gate-off",
                occurred_at=datetime.now(timezone.utc),
                idempotency_key="gate-off",
            )
    finally:
        await client.close()

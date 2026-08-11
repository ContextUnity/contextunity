"""Real SDK → gRPC auth → strict Trace/Outcome → SQLite learning roundtrip."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextToken
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.router.cortex.router_censor import GraphRunControlPolicy
from contextunity.router.cortex.router_censor_runtime import RouterCensorRuntime
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    TerminalReason,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.service.mixins.execution.execution_trace_finalization import (
    terminal_trace_wire,
)
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
    _build_final_verdict,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    RuntimeEvidenceSetup,
)

pytestmark = pytest.mark.inproc


async def _assert_outcome_roundtrip(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    trace_token: ContextToken,
    admin_token: ContextToken,
) -> tuple[str, str, str]:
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
    evidence_client = MagicMock()
    evidence_client.query_debug_cases = AsyncMock(return_value=[])
    evidence_client.query_recurring_faults = AsyncMock(return_value=[])
    evidence_client.query_synapses = AsyncMock(
        return_value=[
            {
                "id": str(attributed["id"]),
                "graph_name": "project:p:g",
                "node_name": "verifier",
                "q_composite": 0.5,
            }
        ]
    )
    with patch(
        "contextunity.router.cortex.compiler.platform_tools.brain.client.get_brain_client",
        return_value=evidence_client,
    ):
        verdict = await censor.evaluate(
            state=cast(GraphState, {"__token__": trace_token}),
            node_name="verifier",
            result=cast(
                StateUpdate,
                {
                    "__control_progress__": {
                        "schema_version": "contextunity.control-progress/v1",
                        "verifier_ref": "node:verifier",
                        "progress_hash": "d" * 64,
                    }
                },
            ),
        )
    assert verdict.action == "continue"
    assert censor.attribution_candidates == (UUID(str(attributed["id"])),)
    snapshot = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
        duration_ms=2,
        provenance=("router:secured-execution",),
        security_flags=("auth:verified",),
    )
    setup = RuntimeEvidenceSetup(
        metadata={},
        callbacks=[recorder],
        auto_tracer=recorder,
        run_recorder=recorder,
        context_token=None,
        router_censor=censor,
    )
    snapshot = replace(snapshot, final_verdict=_build_final_verdict(snapshot, setup))
    content = terminal_trace_wire(snapshot, agent_id="router", session_id=None, user_id=None)
    assert snapshot.final_verdict is not None
    verdict_digest = snapshot.final_verdict.verdict_digest.value
    trace_writer = BrainClient(host=brain_grpc_addr, token=trace_token, tenant_id="tenant-a")
    admin = BrainClient(host=brain_grpc_addr, token=admin_token, tenant_id="tenant-a")
    await trace_writer.finalize_execution_trace(terminal_trace=content)

    observed_at = datetime.now(timezone.utc)

    async def report_once() -> dict[str, object]:
        result = await admin.report_outcome_observation(
            trace_id=trace_id,
            graph_run_id=run_id,
            verdict_digest=verdict_digest,
            observation_kind="verified_success",
            source_ref="review:operator",
            occurred_at=observed_at,
            idempotency_key="operator-review-success",
        )
        return dict(result)

    first, replay = await asyncio.gather(report_once(), report_once())

    assert sorted((first["decision"], replay["decision"])) == ["applied", "duplicate"]
    rows = await memory.query_synapses(min_q=0.0)
    by_id = {row["id"]: row for row in rows}
    assert by_id[str(attributed["id"])]["q_action"] > 0.5
    assert by_id[str(unrelated["id"])]["q_action"] == 0.5
    assert by_id[str(attributed["id"])]["metadata"].get("processed_reward_events") in (
        None,
        [],
    )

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
) -> None:
    await _assert_outcome_roundtrip(brain_grpc_addr, memory_token, trace_token, admin_token)


@pytest.mark.asyncio
async def test_report_outcome_observation_live_postgres_transaction_and_rls(
    brain_grpc_addr_postgres: str,
    memory_token: ContextToken,
    trace_token: ContextToken,
    admin_token: ContextToken,
    admin_token_other_tenant: ContextToken,
) -> None:
    trace_id, run_id, verdict_digest = await _assert_outcome_roundtrip(
        brain_grpc_addr_postgres, memory_token, trace_token, admin_token
    )
    foreign_admin = BrainClient(
        host=brain_grpc_addr_postgres,
        token=admin_token_other_tenant,
        tenant_id="tenant-b",
    )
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
    await foreign_admin.close()


@pytest.mark.asyncio
async def test_report_outcome_observation_gate_off_fails_before_storage(
    brain_grpc_addr: str,
    admin_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config import get_core_config

    monkeypatch.setattr(get_core_config().synapses, "outcome_resolver_enabled", False)
    client = BrainClient(host=brain_grpc_addr, token=admin_token, tenant_id="tenant-a")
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
    await client.close()

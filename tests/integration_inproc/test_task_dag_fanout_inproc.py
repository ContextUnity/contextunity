"""In-process three-slot Task-DAG fan-out/fan-in proof through the real Blackboard."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core import ContextToken
from contextunity.core.sdk import BrainClient
from contextunity.router.core.context import (
    reset_current_access_token,
    set_current_access_token,
)
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.task_dag import CoordinationFrame, FanoutContributionRequest
from contextunity.router.cortex.task_dag_runtime import resolve_complete_fan_in
from contextunity.router.cortex.types import GraphState, NodeFunc, StateUpdate, is_graph_state
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder
from langchain_core.runnables import RunnableConfig

pytestmark = pytest.mark.inproc


def _bind_inproc_brain(brain_grpc_addr: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def brain_client(tenant_id: str, access_token: ContextToken) -> BrainClient:
        return BrainClient(host=brain_grpc_addr, token=access_token, tenant_id=tenant_id)

    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.brain.client.get_brain_client",
        brain_client,
    )


def _graph_state(
    *,
    token: ContextToken,
    tenant_id: str,
    extra: dict[str, object] | None = None,
) -> GraphState:
    payload: dict[str, object] = {
        "messages": [],
        "metadata": {},
        "tenant_id": tenant_id,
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
    if extra is not None:
        payload.update(extra)
    assert is_graph_state(payload)
    return payload


def _branch(payload_value: str) -> NodeFunc:
    async def _branch_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        return {"raw_branch_value": payload_value}

    return _branch_node


@pytest.mark.asyncio
async def test_three_slot_fanout_is_ref_only_and_fanin_resolves_in_declared_order(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The live production adapters retain refs in GraphState and resolve only at fan-in."""
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex import task_dag_runtime
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    _bind_inproc_brain(brain_grpc_addr, monkeypatch)
    run_id = UUID("00000000-0000-4000-8000-000000000301")
    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="user-1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=run_id,
        trace_id=UUID("00000000-0000-4000-8000-000000000302"),
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=run_id, trace_id=identity.trace_id),
    )
    monkeypatch.setattr(task_dag_runtime, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(task_dag_runtime, "get_active_runtime_evidence_identity", lambda: identity)
    monkeypatch.setattr(task_dag_runtime, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_chronos", lambda: None)

    slots = ("source-vector", "source-sql", "source-web")
    token_ref = set_current_access_token(memory_token)
    frame: CoordinationFrame | None = None
    try:
        for index, slot_id in enumerate(slots):
            secure_branch = make_secure_node(
                f"retrieve-{index}",
                _branch(f"payload-{slot_id}"),
                {"pii_masking": False},
                requires_llm=False,
                pass_through_token=True,
            )
            state = _graph_state(
                token=memory_token,
                tenant_id=identity.tenant_id,
                extra={
                    "metadata": {
                        "graph_name": identity.graph_id,
                        "project_config": {
                            "project_id": identity.project_id,
                            "registration_hash": "a" * 64,
                            "allowed_tenants": [identity.tenant_id],
                            "graph": {identity.graph_id: {"config": {}}},
                        },
                    },
                    "__dag_contribution": FanoutContributionRequest(
                        dag_id=identity.graph_id,
                        group_id="fanout:intent-route",
                        slot_id=slot_id,
                        expected_slots=slots,
                        run_id=identity.run_id,
                        tenant_id=identity.tenant_id,
                    ).as_state_value(),
                },
            )
            config: RunnableConfig = {"metadata": {"langgraph_step": index}}
            update = await secure_branch(state, config)
            assert set(update) == {"coordination_frame", "__source_binding__"}
            update_frame = update["coordination_frame"]
            assert isinstance(update_frame, CoordinationFrame)
            if frame is None:
                frame = update_frame
            else:
                for contribution in update_frame.contributions:
                    frame = frame.add(contribution)

        assert frame is not None
        resolved = await resolve_complete_fan_in(
            state=_graph_state(token=memory_token, tenant_id=identity.tenant_id),
            frame=frame,
        )
    finally:
        reset_current_access_token(token_ref)

    assert [payload["raw_branch_value"] for payload in resolved] == [
        "payload-source-vector",
        "payload-source-sql",
        "payload-source-web",
    ]
    snapshot = recorder.control_snapshot()
    assert len(snapshot.contribution_refs) == 3
    assert len(snapshot.fan_in_refs) == 1

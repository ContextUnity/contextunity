"""Runtime Task-DAG contribution publication and fan-in tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.task_dag import CoordinationFrame, TaskDagLifecycleError
from contextunity.router.cortex.task_dag_runtime import (
    append_fanout_contribution,
    resolve_complete_fan_in,
)
from contextunity.router.modules.observability.run_evidence import EvidenceHash, ExecutionIdentity


class _Recorder:
    def __init__(self) -> None:
        self.refs: list[object] = []
        self.fan_in_refs: list[object] = []

    def record_contribution(self, *, contribution_ref: object, integrity_verified: bool) -> None:
        assert integrity_verified is True
        self.refs.append(contribution_ref)

    def record_fan_in(self, *, fan_in_ref: object) -> None:
        self.fan_in_refs.append(fan_in_ref)


def _identity() -> ExecutionIdentity:
    return ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=UUID("00000000-0000-4000-8000-000000000001"),
        trace_id=UUID("00000000-0000-4000-8000-000000000002"),
        registration_hash=EvidenceHash("a" * 64),
    )


def _state() -> dict[str, object]:
    identity = _identity()
    return {
        "__token__": ContextToken(
            token_id="task-dag-test",
            user_id="user-1",
            allowed_tenants=(identity.tenant_id,),
            permissions=("brain:write",),
        ),
        "__dag_contribution": {
            "schema_version": "contextunity.fanout-contribution-request/v1",
            "dag_id": identity.graph_id,
            "group_id": "fanout:intent_route",
            "slot_id": "source-a",
            "expected_slots": ["source-a"],
            "run_id": str(identity.run_id),
            "tenant_id": identity.tenant_id,
        },
    }


@pytest.mark.asyncio
async def test_declared_branch_writes_ref_records_contribution_and_attaches_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import task_dag_runtime
    from contextunity.router.cortex.compiler.platform_tools.brain import client

    recorder = _Recorder()
    identity = _identity()
    monkeypatch.setattr(task_dag_runtime, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(task_dag_runtime, "get_active_runtime_evidence_identity", lambda: identity)
    monkeypatch.setattr(task_dag_runtime, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(client, "get_brain_client", lambda tenant_id, token: object())
    monkeypatch.setattr(
        task_dag_runtime,
        "maybe_pass_by_ref",
        AsyncMock(
            return_value=ContextUnit(
                payload={
                    "memory_ref": "00000000-0000-4000-8000-000000000003",
                    "ref_kind": "blackboard",
                    "content_hash": "sha256:" + "b" * 64,
                    "expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
                    "origin_tenant_id": identity.tenant_id,
                }
            )
        ),
    )

    attempt_id = UUID("00000000-0000-4000-8000-000000000004")
    update = await append_fanout_contribution(
        state=_state(),
        node_name="retrieve",
        update={"result": "raw payload must not remain in GraphState"},
        attempt_id=attempt_id,
    )

    frame = update["coordination_frame"]
    assert isinstance(frame, CoordinationFrame)
    contribution = frame.require_complete()[0]
    assert contribution.slot_id == "source-a"
    assert contribution.attempt_id == attempt_id
    assert "result" not in update
    assert update["__source_binding__"] == "source-a"
    assert len(recorder.refs) == 1
    monkeypatch.setattr(
        task_dag_runtime,
        "resolve_pass_by_ref_batch",
        AsyncMock(return_value=[ContextUnit(payload={"result": "resolved"})]),
    )

    resolved = await resolve_complete_fan_in(
        state={"__token__": _state()["__token__"]},
        frame=frame,
    )

    assert resolved == ({"result": "resolved"},)
    assert len(recorder.fan_in_refs) == 1


@pytest.mark.asyncio
async def test_fan_in_requires_all_slots_before_blackboard_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import task_dag_runtime

    identity = _identity()
    monkeypatch.setattr(task_dag_runtime, "get_active_runtime_evidence_identity", lambda: identity)
    frame = CoordinationFrame.empty(
        dag_id=identity.graph_id,
        group_id="fanout:intent_route",
        run_id=identity.run_id,
        tenant_id=identity.tenant_id,
        expected_slots=("source-a", "source-b"),
    )

    with pytest.raises(TaskDagLifecycleError, match="missing expected slots"):
        await resolve_complete_fan_in(
            state={"__token__": _state()["__token__"]},
            frame=frame,
        )

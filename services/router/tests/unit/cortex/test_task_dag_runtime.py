"""Task-DAG fan-in rejection remains fail-closed before Brain access."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex import task_dag_runtime
from contextunity.router.cortex.task_dag import CoordinationFrame, TaskDagLifecycleError
from contextunity.router.cortex.task_dag_runtime import resolve_complete_fan_in
from contextunity.router.cortex.types import require_graph_state
from contextunity.router.modules.observability.run_evidence import EvidenceHash, ExecutionIdentity


def _identity() -> ExecutionIdentity:
    return ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=UUID("00000000-0000-4000-8000-000000000001"),
        trace_id=UUID("00000000-0000-4000-8000-000000000002"),
        registration_hash=EvidenceHash("a" * 64),
    )


@pytest.mark.asyncio
async def test_fan_in_requires_all_slots_before_blackboard_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = UUID("00000000-0000-4000-8000-000000000001")
    frame = CoordinationFrame.empty(
        dag_id="graph-1",
        group_id="fanout:intent_route",
        run_id=run_id,
        tenant_id="tenant-1",
        expected_slots=("source-a", "source-b"),
    )
    state = require_graph_state(
        {
            "__token__": ContextToken(
                token_id="task-dag-test",
                user_id="user-1",
                allowed_tenants=("tenant-1",),
                permissions=("brain:write",),
            )
        }
    )
    monkeypatch.setattr(task_dag_runtime, "get_active_runtime_evidence_identity", _identity)

    with pytest.raises(TaskDagLifecycleError, match="missing expected slots"):
        await resolve_complete_fan_in(state=state, frame=frame)


pytestmark = pytest.mark.ordinary

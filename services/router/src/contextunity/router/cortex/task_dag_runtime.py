"""Runtime publication of closed Task-DAG branch contributions.

Only a declared guarded fan-out may call this adapter.  It writes branch payloads
through the existing tenant-scoped Blackboard PassByRef contract and returns
Router-owned coordination metadata; it never exposes payload bytes to Trace or
UDB.
"""

from __future__ import annotations

import re
from uuid import UUID, uuid4

from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError
from contextunity.core.passbyref import (
    is_pass_by_ref,
    maybe_pass_by_ref,
    resolve_pass_by_ref_batch,
)
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import ContextUnitPayload, is_json_dict

from contextunity.router.cortex.task_dag import (
    DAG_CONTRIBUTION_STATE_KEY,
    CoordinationFrame,
    FanInResolution,
    GraphContribution,
    TaskDagLifecycleError,
    parse_fanout_contribution_request,
    payload_ref_from_pass_by_ref_envelope,
)
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.observability.run_evidence import ContributionRef
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
    get_active_runtime_evidence_identity,
    task_dag_lifecycle_enabled,
)

_LTREE_LABEL = re.compile(r"[^a-zA-Z0-9_]")


def _scope_label(value: str) -> str:
    return _LTREE_LABEL.sub("_", value) or "_"


async def append_fanout_contribution(
    *,
    state: GraphState,
    node_name: str,
    update: StateUpdate,
    attempt_id: UUID | None = None,
) -> StateUpdate:
    """Persist one declared branch payload ref and attach its coordination frame.

    Gate-off calls retain the exact prior state update.  Gate-on has no fallback:
    an absent trusted identity, token, JSON payload, Blackboard write, or malformed
    reference rejects before an unvalidated contribution can reach a join.
    """
    if not task_dag_lifecycle_enabled():
        return update

    request = parse_fanout_contribution_request(state.get(DAG_CONTRIBUTION_STATE_KEY))
    if request is None:
        return update
    identity = get_active_runtime_evidence_identity()
    recorder = get_active_run_recorder()
    if identity is None or recorder is None:
        raise TaskDagLifecycleError("Task-DAG contribution requires active runtime evidence")
    if (
        request.dag_id != identity.graph_id
        or request.run_id != identity.run_id
        or request.tenant_id != identity.tenant_id
    ):
        raise TaskDagLifecycleError(
            "Task-DAG contribution request conflicts with execution identity"
        )
    token = state.get("__token__")
    if not isinstance(token, ContextToken):
        raise SecurityError("Task-DAG contribution requires an attenuated node token")
    if not is_json_dict(update):
        raise TaskDagLifecycleError("Task-DAG branch update must be a JSON object")

    from contextunity.router.cortex.compiler.platform_tools.brain.client import get_brain_client

    converted = await maybe_pass_by_ref(
        ContextUnit(payload=dict(update)),
        tenant_id=identity.tenant_id,
        scope_path=(
            f"{_scope_label(identity.tenant_id)}.dag."
            f"{_scope_label(identity.graph_id)}.{_scope_label(request.group_id)}"
        ),
        brain_client=get_brain_client(identity.tenant_id, token),
        threshold_bytes=0,
        created_by=f"router:dag:{node_name}",
    )
    if not is_pass_by_ref(converted.payload):
        raise TaskDagLifecycleError("Task-DAG branch payload did not produce a PassByRef envelope")
    payload_ref = payload_ref_from_pass_by_ref_envelope(
        converted.payload,
        tenant_id=identity.tenant_id,
    )
    contribution = GraphContribution(
        contribution_ref=ContributionRef(uuid4()),
        dag_id=request.dag_id,
        group_id=request.group_id,
        slot_id=request.slot_id,
        producer_node_id=node_name,
        attempt_id=attempt_id or uuid4(),
        run_id=identity.run_id,
        tenant_id=identity.tenant_id,
        payload_ref=payload_ref,
    )
    frame = CoordinationFrame.empty(
        dag_id=request.dag_id,
        group_id=request.group_id,
        run_id=identity.run_id,
        tenant_id=identity.tenant_id,
        expected_slots=request.expected_slots,
    ).add(contribution)
    recorder.record_contribution(
        contribution_ref=contribution.contribution_ref,
        integrity_verified=True,
    )
    contribution_update: StateUpdate = {
        "coordination_frame": frame,
        "__source_binding__": request.slot_id,
    }
    return contribution_update


async def resolve_complete_fan_in(
    *,
    state: GraphState,
    frame: CoordinationFrame,
) -> tuple[ContextUnitPayload, ...]:
    """Validate and resolve every declared branch ref through one Blackboard read."""
    identity = get_active_runtime_evidence_identity()
    if identity is None:
        raise TaskDagLifecycleError("Task-DAG fan-in requires active runtime evidence")
    if (
        frame.dag_id != identity.graph_id
        or frame.run_id != identity.run_id
        or frame.tenant_id != identity.tenant_id
    ):
        raise TaskDagLifecycleError("Task-DAG fan-in frame conflicts with execution identity")
    token = state.get("__token__")
    if not isinstance(token, ContextToken):
        raise SecurityError("Task-DAG fan-in requires an attenuated node token")
    resolution = FanInResolution.from_complete_frame(frame)
    recorder = get_active_run_recorder()
    if recorder is None:
        raise TaskDagLifecycleError("Task-DAG fan-in requires active runtime evidence")
    units: list[ContextUnit] = []
    for contribution in frame.require_complete():
        payload_ref = contribution.payload_ref
        envelope: ContextUnitPayload = {
            "memory_ref": str(payload_ref.memory_ref),
            "ref_kind": "blackboard",
            "content_hash": f"sha256:{payload_ref.content_hash.value}",
            "expires_at": payload_ref.expires_at.isoformat()
            if payload_ref.expires_at is not None
            else None,
            "origin_tenant_id": payload_ref.origin_tenant_id,
        }
        units.append(ContextUnit(payload=envelope))
    from contextunity.router.cortex.compiler.platform_tools.brain.client import get_brain_client

    resolved = await resolve_pass_by_ref_batch(
        units,
        tenant_id=identity.tenant_id,
        brain_client=get_brain_client(identity.tenant_id, token),
    )
    recorder.record_fan_in(fan_in_ref=resolution.fan_in_ref)
    return tuple(unit.payload for unit in resolved)


__all__ = ["append_fanout_contribution", "resolve_complete_fan_in"]

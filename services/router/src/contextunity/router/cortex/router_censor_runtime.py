"""Secured RouterCensor evidence resolution and action application."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Protocol
from uuid import UUID, uuid4

from contextunity.core import ContextToken
from contextunity.core.exceptions import ContextUnityError, SecurityError
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.types import is_json_dict
from contextunity.core.udb import DebugCase, DebugCaseQuery

from contextunity.router.cortex.router_censor import (
    CensorFaultEvidence,
    CoordinationSummary,
    GraphRunControlPolicy,
    ReferenceIntegrity,
    ResolvedControlEvidence,
    RouterCensor,
    RouterCensorVerdict,
    SynapseQEvidence,
)
from contextunity.router.cortex.task_dag import CoordinationFrame
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.observability.run_evidence import (
    ControlAction,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
    ReplanRequestEvidence,
)
from contextunity.router.modules.observability.run_recorder_port import RunRecorder

_MAX_EXTERNAL_EVIDENCE = 8


class RouterCensorBrainReader(Protocol):
    async def query_debug_cases(self, query: DebugCaseQuery) -> list[DebugCase]: ...

    async def query_recurring_faults(self, query: DebugCaseQuery) -> list[DebugCase]: ...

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
    ) -> list[SynapseRecord]: ...


class RouterCensorControlError(ContextUnityError):
    code = "ROUTER_CENSOR_CONTROLLED"
    message = "RouterCensor terminated the current GraphRun"

    def __init__(self, verdict: RouterCensorVerdict) -> None:
        self.verdict = verdict
        super().__init__(action=verdict.action, reason=verdict.reason)


class RouterCensorRetryRequested(RouterCensorControlError):
    code = "ROUTER_CENSOR_RETRY_REQUESTED"


class RouterCensorReplanRequested(RouterCensorControlError):
    code = "ROUTER_CENSOR_REPLAN_REQUESTED"


class RouterCensorSoftAbort(RouterCensorControlError):
    code = "ROUTER_CENSOR_ABORT_SOFT"


class RouterCensorHardAbort(RouterCensorControlError):
    code = "ROUTER_CENSOR_ABORT_HARD"


class RouterCensorHumanReviewRequired(RouterCensorControlError):
    code = "ROUTER_CENSOR_HUMAN_REVIEW_REQUIRED"


def get_active_censor_memory_depth() -> str | None:
    """Read mutable request-owned degradation state across child task contexts."""
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_router_censor,
    )

    runtime = get_active_router_censor()
    return runtime.effective_memory_depth if runtime is not None else None


class RouterCensorEvidenceReader:
    """Bounded tenant-scoped UDB and BrainSynapse projection."""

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
        if not token.can_access_tenant(identity.tenant_id):
            raise SecurityError("RouterCensor evidence token cannot access execution tenant")
        from contextunity.router.cortex.compiler.platform_tools.brain.client import (
            get_brain_client,
        )

        client: RouterCensorBrainReader = get_brain_client(identity.tenant_id, token)
        try:
            open_cases, recurring_cases, synapses = await asyncio.gather(
                client.query_debug_cases(
                    DebugCaseQuery(state="open", limit=_MAX_EXTERNAL_EVIDENCE)
                ),
                client.query_recurring_faults(
                    DebugCaseQuery(
                        state="open",
                        minimum_fault_count=2,
                        limit=_MAX_EXTERNAL_EVIDENCE,
                    )
                ),
                client.query_synapses(
                    tenant_id=identity.tenant_id,
                    action_type="node_execution",
                    min_q=0.0,
                    limit=_MAX_EXTERNAL_EVIDENCE,
                ),
            )
        except Exception:
            return (), (), "missing"

        refs_by_case: dict[UUID, list[FaultRef]] = {}
        for ref in current_fault_refs:
            if ref.case_ref_id is not None:
                refs_by_case.setdefault(ref.case_ref_id, []).append(ref)
        cases_by_id: dict[UUID, DebugCase] = {}
        for case in (*open_cases, *recurring_cases):
            if case.tenant_id != identity.tenant_id:
                return (), (), "mismatch"
            if case.case_id in refs_by_case:
                cases_by_id[case.case_id] = case
        try:
            faults = tuple(
                CensorFaultEvidence(
                    fault_ref=next(
                        (
                            ref
                            for ref in refs_by_case[case.case_id]
                            if ref.attempt_id == node_attempt_id
                        ),
                        refs_by_case[case.case_id][0],
                    ),
                    fault_class=case.fault_class,
                    retryable=case.fault_class in {"infra_fault", "upstream_fault"},
                    recurrence_count=case.fault_count,
                    current_attempt=any(
                        ref.attempt_id == node_attempt_id for ref in refs_by_case[case.case_id]
                    )
                    if node_attempt_id is not None
                    else False,
                )
                for case in tuple(cases_by_id.values())[:_MAX_EXTERNAL_EVIDENCE]
            )
        except ValueError:
            return (), (), "mismatch"

        q_evidence: list[SynapseQEvidence] = []
        for record in synapses:
            if (
                record.get("graph_name") != identity.graph_id
                or record.get("node_name") != node_name
            ):
                continue
            raw_id = record.get("id")
            raw_q = record.get("q_composite")
            if not isinstance(raw_id, str) or not isinstance(raw_q, (int, float)):
                return faults, (), "mismatch"
            try:
                synapse_id = UUID(raw_id)
            except ValueError:
                return faults, (), "mismatch"
            try:
                q_evidence.append(SynapseQEvidence(synapse_id=synapse_id, q_composite=float(raw_q)))
            except ValueError:
                return faults, (), "mismatch"
            if len(q_evidence) >= _MAX_EXTERNAL_EVIDENCE:
                break
        expected_case_ids = {
            ref.case_ref_id for ref in current_fault_refs if ref.case_ref_id is not None
        }
        unresolved_fault = any(ref.case_ref_id is None for ref in current_fault_refs) or not (
            expected_case_ids.issubset(cases_by_id)
        )
        return faults, tuple(q_evidence), "missing" if unresolved_fault else "verified"


def _coordination_summary(state: GraphState, result: StateUpdate) -> CoordinationSummary | None:
    raw = result.get("coordination_frame", state.get("coordination_frame"))
    if not isinstance(raw, CoordinationFrame):
        return None
    received = len(raw.contributions)
    expected = len(raw.expected_slots)
    return CoordinationSummary(
        expected_slots=expected,
        received_slots=received,
        missing_slots=expected - received,
        integrity_verified=True,
    )


def _closed_stagnation_hash(
    *,
    node_name: str,
    recorder: RunRecorder,
) -> EvidenceHash:
    snapshot = recorder.control_snapshot()
    material = {
        "node_name": node_name,
        "contribution_refs": [str(ref.ref_id) for ref in snapshot.contribution_refs],
        "fault_refs": [str(ref.ref_id) for ref in snapshot.fault_refs],
        "effect_hashes": [receipt.effect_or_result_hash for receipt in snapshot.effect_receipts],
        "fan_in_refs": [str(ref.ref_id) for ref in snapshot.fan_in_refs],
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return EvidenceHash(hashlib.sha256(encoded).hexdigest())


def _verified_progress(
    *,
    policy: GraphRunControlPolicy,
    node_name: str,
    result: StateUpdate,
) -> tuple[EvidenceHash | None, ReferenceIntegrity]:
    raw = result.get("__control_progress__")
    verifier_node = policy.verifier_ref.removeprefix("node:")
    if raw is None:
        return None, "verified"
    if node_name != verifier_node:
        return None, "mismatch"
    if not is_json_dict(raw) or set(raw) != {
        "schema_version",
        "verifier_ref",
        "progress_hash",
    }:
        return None, "mismatch"
    if (
        raw.get("schema_version") != "contextunity.control-progress/v1"
        or raw.get("verifier_ref") != policy.verifier_ref
    ):
        return None, "mismatch"
    digest = raw.get("progress_hash")
    if not isinstance(digest, str):
        return None, "mismatch"
    try:
        return EvidenceHash(digest.removeprefix("sha256:")), "verified"
    except ValueError:
        return None, "mismatch"


def _persisted_replan_request(verdict: RouterCensorVerdict) -> ReplanRequestEvidence | None:
    request = verdict.replan_request
    if request is None:
        return None
    return ReplanRequestEvidence(
        run_id=request.run_id,
        reason=request.reason,
        verifier_ref=request.verifier_ref,
        policy_digest=request.policy_digest,
        plan_correlation=request.plan_correlation,
        failed_task_ids=request.failed_task_ids,
        stalled_task_ids=request.stalled_task_ids,
        remaining_provider_attempts=request.remaining_provider_attempts,
        remaining_node_attempts=request.remaining_node_attempts,
        remaining_graph_cycles=request.remaining_graph_cycles,
        remaining_side_effect_attempts=request.remaining_side_effect_attempts,
        remaining_input_tokens=request.remaining_input_tokens,
        remaining_output_tokens=request.remaining_output_tokens,
        remaining_cost_micros=request.remaining_cost_micros,
        remaining_wall_time_ms=request.remaining_wall_time_ms,
        fault_refs=request.fault_refs,
        effect_receipt_refs=request.effect_receipt_refs,
        progress_hashes=request.progress_hashes,
        stagnation_hashes=request.stagnation_hashes,
    )


def _verdict_refs(
    policy: GraphRunControlPolicy,
    verdict: RouterCensorVerdict,
    synapses: tuple[SynapseQEvidence, ...],
) -> tuple[str, ...]:
    refs = [
        f"policy:{policy.policy_digest.value}",
        f"verifier:{policy.verifier_ref}",
    ]
    refs.extend(f"fault:{ref.ref_id}" for ref in verdict.fault_refs)
    refs.extend(f"effect:{ref.ref_id}" for ref in verdict.effect_receipt_refs)
    refs.extend(f"synapse:{item.synapse_id}" for item in synapses)
    return tuple(refs[:64])


class RouterCensorRuntime:
    """One request-scoped RouterCensor composition root."""

    def __init__(
        self,
        *,
        policy: GraphRunControlPolicy,
        identity: ExecutionIdentity,
        recorder: RunRecorder,
        evidence_reader: RouterCensorEvidenceReader | None = None,
    ) -> None:
        self.policy = policy
        self.identity = identity
        self.recorder = recorder
        self.evidence_reader = evidence_reader or RouterCensorEvidenceReader()
        self._effective_memory_depth: str | None = None
        self._final_fault_class: str | None = None
        self._attribution_candidates: tuple[UUID, ...] = ()

    @property
    def final_fault_class(self) -> str | None:
        return self._final_fault_class

    @property
    def attribution_candidates(self) -> tuple[UUID, ...]:
        return self._attribution_candidates

    @property
    def effective_memory_depth(self) -> str | None:
        """Return request-scoped degradation without task-local token ownership."""
        return self._effective_memory_depth

    async def evaluate(
        self,
        *,
        state: GraphState,
        node_name: str,
        result: StateUpdate,
        node_failed: bool = False,
        node_attempt_id: UUID | None = None,
    ) -> RouterCensorVerdict:
        snapshot_before_read = self.recorder.control_snapshot()
        token = state.get("__token__")
        if not isinstance(token, ContextToken):
            faults: tuple[CensorFaultEvidence, ...] = ()
            synapses: tuple[SynapseQEvidence, ...] = ()
            integrity: ReferenceIntegrity = "missing"
        else:
            faults, synapses, integrity = await self.evidence_reader.read(
                identity=self.identity,
                token=token,
                current_fault_refs=snapshot_before_read.fault_refs,
                node_name=node_name,
                node_attempt_id=node_attempt_id,
            )
        self._attribution_candidates = tuple(item.synapse_id for item in synapses)
        self._final_fault_class = next(
            (item.fault_class for item in faults if item.current_attempt),
            faults[0].fault_class if faults else None,
        )
        progress_hash, progress_integrity = _verified_progress(
            policy=self.policy,
            node_name=node_name,
            result=result,
        )
        if progress_integrity != "verified":
            integrity = progress_integrity
        self.recorder.record_control_progress(
            progress_hash=progress_hash,
            stagnation_hash=_closed_stagnation_hash(
                node_name=node_name,
                recorder=self.recorder,
            ),
        )
        known_faults = set(self.recorder.control_snapshot().fault_refs)
        for fault in faults:
            if fault.fault_ref not in known_faults:
                self.recorder.record_fault(fault_ref=fault.fault_ref)
                known_faults.add(fault.fault_ref)
        try:
            coordination = _coordination_summary(state, result)
        except ValueError:
            coordination = None
            integrity = "mismatch"
        snapshot = self.recorder.control_snapshot()
        recent_stagnation = snapshot.stagnation_hashes[-self.policy.stagnation_window :]
        is_stagnating = (
            len(recent_stagnation) == self.policy.stagnation_window
            and len(set(recent_stagnation)) == 1
        )
        evidence = ResolvedControlEvidence(
            run_id=self.identity.run_id,
            snapshot=snapshot,
            faults=faults,
            synapses=synapses,
            coordination=coordination,
            reference_integrity=integrity,
            plan_correlation=self.identity.plan_correlation,
            failed_task_ids=(node_name,) if node_failed else (),
            stalled_task_ids=(node_name,) if is_stagnating and not node_failed else (),
        )
        verdict = RouterCensor().decide(self.policy, evidence)
        self.recorder.record_control_verdict(
            uuid4(),
            action=verdict.action,
            reason=verdict.reason,
            evidence_refs=_verdict_refs(self.policy, verdict, synapses),
            replan_request=_persisted_replan_request(verdict),
        )
        return verdict

    def enforce(self, verdict: RouterCensorVerdict) -> None:
        action: ControlAction = verdict.action
        if action == "continue":
            return
        if action == "degrade":
            self._effective_memory_depth = "shallow"
            return
        if action == "retry":
            raise RouterCensorRetryRequested(verdict)
        if action == "request_replan":
            raise RouterCensorReplanRequested(verdict)
        if action == "abort_soft":
            raise RouterCensorSoftAbort(verdict)
        if action == "abort_hard":
            raise RouterCensorHardAbort(verdict)
        raise RouterCensorHumanReviewRequired(verdict)

    def reset(self) -> None:
        self._effective_memory_depth = None
        self._final_fault_class = None
        self._attribution_candidates = ()


__all__ = [
    "RouterCensorBrainReader",
    "RouterCensorControlError",
    "RouterCensorEvidenceReader",
    "RouterCensorHardAbort",
    "RouterCensorHumanReviewRequired",
    "RouterCensorReplanRequested",
    "RouterCensorRetryRequested",
    "RouterCensorRuntime",
    "RouterCensorSoftAbort",
    "get_active_censor_memory_depth",
]

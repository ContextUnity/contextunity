"""Strict public contract tests for Brain-owned consolidation runs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationActivityResult,
    ConsolidationDraft,
    ConsolidationEngramRef,
    ConsolidationEvidenceSnapshot,
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunExplanation,
    ConsolidationRunLifecycle,
    ConsolidationWorkerResult,
    GraphFanInRef,
    decode_consolidation_request,
    decode_consolidation_run_explanation,
    encode_consolidation_request,
    encode_consolidation_run_explanation,
)
from contextunity.core.consolidation_worker_auth import (
    CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID,
    is_consolidation_worker_execute_token,
)
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import is_object_dict, is_object_list
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def _request(**changes: object) -> ConsolidationRequest:
    """Construct a minimal immutable caller request through the public contract."""
    payload: dict[str, object] = {
        "operation_id": uuid4(),
        "scope": {"mode": "tenant"},
        "evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},),
    }
    payload.update(changes)
    return ConsolidationRequest.model_validate(payload)


def _evidence_refs() -> tuple[dict[str, object], ...]:
    """Return one value for every existing closed Engram evidence-ref shape."""
    artifact_identity = {
        "tenant_id": "tenant-a",
        "project_id": "project-a",
        "user_id": "user-a",
        "trace_id": str(uuid4()),
        "graph_run_id": str(uuid4()),
        "invocation_id": str(uuid4()),
        "provider_attempt_id": str(uuid4()),
        "artifact_kind": "model_io",
    }
    uuid_refs: tuple[dict[str, object], ...] = tuple(
        {"kind": kind, "id": str(uuid4())}
        for kind in ("brain_cell", "brain_synapse", "final_verdict", "execution_trace")
    )
    return (
        *uuid_refs,
        {"kind": "debug_case", "id": str(uuid4()), "occurrence_id": str(uuid4())},
        {
            "kind": "cell_edge_revision",
            "edge_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "content_hash": "a" * 64,
        },
        {
            "kind": "execution_trace_artifact",
            "artifact_ref": {
                "artifact_id": str(uuid4()),
                "identity": artifact_identity,
                "capture_state": "captured",
                "storage_state": "hot",
                "content_digest": f"hmac-sha256:{'b' * 64}",
                "request_bytes": 0,
                "response_bytes": 0,
            },
        },
    )


def _analysis_hash(value: str) -> str:
    """Return the exact UTF-8 digest expected by the immutable snapshot entry."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _snapshot(**changes: object) -> ConsolidationEvidenceSnapshot:
    """Construct a Brain-prepared immutable Worker analysis snapshot."""
    entries = tuple(
        {
            "evidence_ref": evidence_ref,
            "source_hash": f"{index:x}" * 64,
            "content_hash": _analysis_hash(f"redacted evidence {index}"),
            "redacted_analysis": f"redacted evidence {index}",
        }
        for index, evidence_ref in enumerate(_evidence_refs())
    )
    payload: dict[str, object] = {
        "snapshot_id": uuid4(),
        "run_id": uuid4(),
        "tenant_id": "tenant-a",
        "project_id": "project-a",
        "request_digest": "d" * 64,
        "entries": entries,
    }
    payload.update(changes)
    return ConsolidationEvidenceSnapshot.model_validate(payload)


def _snapshot_for_job(
    request: ConsolidationRequest,
    *,
    run_id: UUID,
    tenant_id: str = "tenant-a",
    project_id: str = "project-a",
) -> ConsolidationEvidenceSnapshot:
    """Materialize exactly one request's evidence for a Worker job contract."""
    entries = tuple(
        {
            "evidence_ref": evidence_ref.model_dump(mode="json"),
            "source_hash": f"{index:x}" * 64,
            "content_hash": _analysis_hash(f"redacted evidence {index}"),
            "redacted_analysis": f"redacted evidence {index}",
        }
        for index, evidence_ref in enumerate(request.evidence_refs)
    )
    return ConsolidationEvidenceSnapshot.model_validate(
        {
            "snapshot_id": uuid4(),
            "run_id": run_id,
            "tenant_id": tenant_id,
            "project_id": project_id,
            "request_digest": request.canonical_digest(),
            "entries": entries,
        }
    )


def _job(
    request: ConsolidationRequest,
    *,
    run_id: UUID,
    snapshot: ConsolidationEvidenceSnapshot | None = None,
    tenant_id: str = "tenant-a",
    project_id: str = "project-a",
    **changes: object,
) -> ConsolidationJob:
    """Construct one Worker transport input through its public immutable contract."""
    payload: dict[str, object] = {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "project_id": project_id,
        "request": request,
        "plan_digest": request.canonical_digest(),
    }
    if snapshot is not None:
        payload["snapshot"] = snapshot
    payload.update(changes)
    return ConsolidationJob.model_validate(payload)


def _draft(request: ConsolidationRequest, *, run_id: UUID) -> ConsolidationDraft:
    """Build the closed, four-result Worker output from one immutable snapshot."""
    snapshot = _snapshot_for_job(request, run_id=run_id)
    results = tuple(
        ConsolidationActivityResult(
            run_id=run_id,
            tenant_id="tenant-a",
            project_id="project-a",
            plan_digest=request.canonical_digest(),
            snapshot_id=snapshot.snapshot_id,
            slot_id=slot_id,
            payload_ref=uuid4(),
            content_hash=_analysis_hash(f"{slot_id} output"),
            redacted_output=f"{slot_id} output",
        )
        for slot_id in CONSOLIDATION_ACTIVITY_SLOTS
    )
    return ConsolidationDraft(
        run_id=run_id,
        tenant_id="tenant-a",
        project_id="project-a",
        plan_digest=request.canonical_digest(),
        snapshot_id=snapshot.snapshot_id,
        markdown=results[2].redacted_output,
        activity_results=results,
        fan_in_refs=tuple(result.fan_in_ref() for result in results),
    )


def test_request_round_trip_and_digest_excludes_retry_identifier() -> None:
    """Wire codecs preserve the closed request while retries retain one digest."""
    first = _request()
    replay = _request(operation_id=uuid4(), evidence_refs=first.evidence_refs)

    assert decode_consolidation_request(encode_consolidation_request(first)) == first
    assert first.canonical_digest() == replay.canonical_digest()


def test_request_rejects_unknown_or_duplicate_evidence() -> None:
    """Only the existing closed EvidenceRef variants are admitted to planning."""
    reference = {"kind": "brain_cell", "id": str(uuid4())}

    with pytest.raises(ValidationError, match="consolidation evidence_refs must be unique"):
        _ = _request(evidence_refs=(reference, reference))
    with pytest.raises(ValidationError):
        _ = _request(evidence_refs=({"kind": "workflow_run", "id": str(uuid4())},))
    with pytest.raises(ValidationError):
        _ = _request(evidence_refs=({"kind": "debug_case", "id": str(uuid4())},))


def test_snapshot_preserves_the_full_engram_evidence_ref_union() -> None:
    """Worker analysis receives each Brain-resolved closed evidence variant intact."""
    snapshot = _snapshot()

    assert tuple(entry.evidence_ref.kind for entry in snapshot.entries) == (
        "brain_cell",
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
        "cell_edge_revision",
        "execution_trace_artifact",
    )
    assert snapshot.expected_slots == CONSOLIDATION_ACTIVITY_SLOTS


def test_snapshot_rejects_duplicate_evidence_or_invalid_digest_hash_or_slots() -> None:
    """Snapshot ownership inputs remain bounded and deterministic before dispatch."""
    snapshot = _snapshot()
    duplicate_entries = (snapshot.entries[0].model_dump(mode="json"),) * 2

    with pytest.raises(ValidationError, match="snapshot evidence_refs must be unique"):
        _ = _snapshot(entries=duplicate_entries)
    with pytest.raises(ValidationError):
        _ = _snapshot(request_digest="not-a-digest")
    with pytest.raises(ValidationError):
        _ = _snapshot(entries=({**snapshot.entries[0].model_dump(mode="json"), "source_hash": "not-a-hash"},))
    with pytest.raises(ValidationError, match="content_hash"):
        _ = _snapshot(entries=({**snapshot.entries[0].model_dump(mode="json"), "content_hash": "a" * 64},))
    with pytest.raises(ValidationError, match="expected_slots"):
        _ = _snapshot(expected_slots=("grouping", "support_contradiction", "draft"))


def test_graph_fan_in_ref_is_a_small_closed_payload_reference() -> None:
    """Shared fan-in coordination carries a result reference, never payload bytes."""
    reference = GraphFanInRef(
        run_id=uuid4(),
        tenant_id="tenant-a",
        slot_id="quality",
        payload_ref=uuid4(),
        content_hash="a" * 64,
    )

    assert reference.slot_id == "quality"
    wire = reference.model_dump(mode="json")
    assert frozenset(wire) == {
        "run_id",
        "tenant_id",
        "slot_id",
        "payload_ref",
        "content_hash",
    }
    with pytest.raises(ValidationError):
        _ = GraphFanInRef.model_validate(
            {
                "run_id": reference.run_id,
                "tenant_id": "tenant-a",
                "slot_id": "fidelity",
                "payload_ref": reference.payload_ref,
                "content_hash": "not-a-hash",
            }
        )
    with pytest.raises(ValidationError):
        _ = GraphFanInRef.model_validate({**wire, "redacted_output": "raw model output"})


def test_run_lifecycle_keeps_owner_bound_activity_receipts_monotonic() -> None:
    """A slot cannot be rebound, completed twice, or failed after completion."""
    run_id = uuid4()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=run_id,
        tenant_id="tenant-a",
        project_id="project-a",
        plan_digest="a" * 64,
        snapshot_id=uuid4(),
    )
    started = lifecycle.start_activity("grouping")
    receipt = GraphFanInRef(
        run_id=run_id,
        tenant_id="tenant-a",
        slot_id="grouping",
        payload_ref=uuid4(),
        content_hash="b" * 64,
    )
    completed = started.complete_activity(receipt)

    assert completed.activity("grouping").states == ("planned", "started", "completed")
    with pytest.raises(ValidationError):
        _ = ConsolidationRunLifecycle.model_validate(
            {**lifecycle.model_dump(mode="json"), "raw_worker_reason": "must_not_persist"}
        )
    with pytest.raises(ValueError, match="not running"):
        _ = completed.complete_activity(receipt)
    with pytest.raises(ValueError, match="owner fence"):
        _ = started.complete_activity(
            GraphFanInRef(
                run_id=run_id,
                tenant_id="tenant-b",
                slot_id="grouping",
                payload_ref=uuid4(),
                content_hash="b" * 64,
            )
        )
    with pytest.raises(ValueError, match="not running"):
        _ = completed.fail_activity("grouping", "execution_failed")


@pytest.mark.parametrize("activity_index", range(len(CONSOLIDATION_ACTIVITY_SLOTS)))
def test_persisted_run_json_rejects_curation_without_each_completed_fan_in(
    activity_index: int,
) -> None:
    """Durable run JSON cannot decode a Curator receipt with one incomplete slot."""
    run_id = uuid4()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=run_id,
        tenant_id="tenant-a",
        project_id="project-a",
        plan_digest="a" * 64,
        snapshot_id=uuid4(),
    )
    for slot_id in CONSOLIDATION_ACTIVITY_SLOTS:
        lifecycle = lifecycle.start_activity(slot_id).complete_activity(
            GraphFanInRef(
                run_id=run_id,
                tenant_id="tenant-a",
                slot_id=slot_id,
                payload_ref=uuid4(),
                content_hash="b" * 64,
            )
        )
    run = ConsolidationRun(
        run_id=run_id,
        operation_id=uuid4(),
        request_digest="a" * 64,
        status="running",
        scope=SearchScope(mode="tenant"),
        lifecycle=lifecycle.start_curation(),
    )
    run_json: object = run.model_dump(mode="json")
    assert is_object_dict(run_json)
    raw_lifecycle = run_json["lifecycle"]
    assert is_object_dict(raw_lifecycle)
    raw_activities = raw_lifecycle["activities"]
    assert is_object_list(raw_activities)
    raw_activity = raw_activities[activity_index]
    assert is_object_dict(raw_activity)
    raw_activity["states"] = ["planned", "started"]
    raw_activity["fan_in_ref"] = None

    with pytest.raises(ValidationError, match="curation requires every activity to complete"):
        _ = ConsolidationRun.model_validate_json(json.dumps(run_json))


def test_run_lifecycle_closes_expected_no_change_without_fan_in() -> None:
    """Expected terminal outcomes retain starts without manufacturing Worker results."""
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=uuid4(),
        tenant_id="tenant-a",
        project_id="project-a",
        plan_digest="a" * 64,
        snapshot_id=uuid4(),
    )

    closed_before_dispatch = lifecycle.close_no_change("snapshot_unavailable")
    closed_after_dispatch = lifecycle.start_activity("grouping").close_no_change("gate_off")

    assert all(activity.states == ("planned", "no_change") for activity in closed_before_dispatch.activities)
    assert closed_after_dispatch.activity("grouping").states == ("planned", "started", "no_change")
    assert all(activity.fan_in_ref is None for activity in closed_after_dispatch.activities)
    with pytest.raises(ValueError, match="already terminal"):
        _ = closed_after_dispatch.close_no_change("worker_no_change")


def test_draft_requires_exact_fresh_four_slot_fan_in() -> None:
    """Worker drafts bind content, owner fence, and all fixed branch receipts."""
    request = _request()
    run_id = uuid4()
    draft = _draft(request, run_id=run_id)

    assert tuple(reference.slot_id for reference in draft.fan_in_refs) == CONSOLIDATION_ACTIVITY_SLOTS
    assert draft.markdown == draft.activity_results[2].redacted_output

    payload = draft.model_dump(mode="json")
    cases: tuple[tuple[str, object], ...] = (
        ("missing", draft.fan_in_refs[:-1]),
        ("duplicate", (draft.fan_in_refs[0], draft.fan_in_refs[0], *draft.fan_in_refs[2:])),
        (
            "conflicting",
            (
                draft.fan_in_refs[0].model_copy(update={"payload_ref": uuid4()}),
                *draft.fan_in_refs[1:],
            ),
        ),
        (
            "fake_content_hash",
            (
                draft.fan_in_refs[0].model_copy(update={"content_hash": "a" * 64}),
                *draft.fan_in_refs[1:],
            ),
        ),
    )
    for _name, fan_in_refs in cases:
        with pytest.raises(ValidationError):
            _ = ConsolidationDraft.model_validate({**payload, "fan_in_refs": fan_in_refs})

    expired_result = draft.activity_results[0].model_copy(update={"snapshot_id": uuid4()})
    with pytest.raises(ValidationError, match="expired"):
        _ = ConsolidationDraft.model_validate(
            {
                **payload,
                "activity_results": (expired_result, *draft.activity_results[1:]),
                "fan_in_refs": (expired_result.fan_in_ref(), *draft.fan_in_refs[1:]),
            },
        )

    with pytest.raises(ValidationError):
        _ = ConsolidationDraft.model_validate({**payload, "markdown": "x" * 65_537})


def test_draft_ready_result_requires_its_exact_bound_draft() -> None:
    """Only a matching typed draft can cross the Worker-to-Brain result seam."""
    request = _request()
    run_id = uuid4()
    draft = _draft(request, run_id=run_id)

    result = ConsolidationWorkerResult(
        run_id=run_id,
        plan_digest=request.canonical_digest(),
        status="draft_ready",
        reason="draft_compiled",
        draft=draft,
    )
    assert result.draft == draft
    with pytest.raises(ValidationError, match="requires a draft"):
        _ = ConsolidationWorkerResult(
            run_id=run_id,
            plan_digest=request.canonical_digest(),
            status="draft_ready",
            reason="draft_compiled",
        )
    with pytest.raises(ValidationError, match="match the run and plan"):
        _ = ConsolidationWorkerResult(
            run_id=uuid4(),
            plan_digest=request.canonical_digest(),
            status="draft_ready",
            reason="draft_compiled",
            draft=draft,
        )
    with pytest.raises(ValidationError, match="only a draft_ready"):
        _ = ConsolidationWorkerResult(
            run_id=run_id,
            plan_digest=request.canonical_digest(),
            status="no_change",
            reason="insufficient_evidence",
            draft=draft,
        )
    with pytest.raises(ValidationError):
        _ = ConsolidationWorkerResult.model_validate(
            {
                "run_id": run_id,
                "plan_digest": request.canonical_digest(),
                "status": "no_change",
                "reason": "untrusted worker stack trace: secret",
            }
        )


@pytest.mark.parametrize(
    ("status", "reason"),
    (
        ("gate_off", "worker_execution_failed"),
        ("no_change", "draft_compiled"),
        ("failed", "insufficient_evidence"),
        ("draft_ready", "worker_gate_off"),
    ),
)
def test_worker_result_rejects_a_reason_for_another_terminal_status(
    status: str,
    reason: str,
) -> None:
    """An untrusted Worker cannot relabel an actionable result as no-change."""
    request = _request()
    run_id = uuid4()
    payload: dict[str, object] = {
        "run_id": run_id,
        "plan_digest": request.canonical_digest(),
        "status": status,
        "reason": reason,
    }
    if status == "draft_ready":
        payload["draft"] = _draft(request, run_id=run_id)

    with pytest.raises(ValidationError, match="reason must match"):
        _ = ConsolidationWorkerResult.model_validate(payload)


def test_consolidation_worker_execute_token_requires_exact_brain_service_claim() -> None:
    """The Worker accepts no tenant- or project-broader consolidation dispatcher."""
    token = ContextToken(
        token_id=CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID,
        permissions=(Permissions.WORKER_EXECUTE,),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("project-a"),
        provenance=(f"service:{CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID}",),
    )

    assert is_consolidation_worker_execute_token(token, tenant_id="tenant-a")
    rejected = (
        replace(token, token_id="ordinary-project-token"),
        replace(token, provenance=("service:other",)),
        replace(token, permissions=(Permissions.WORKER_EXECUTE, Permissions.WORKER_READ)),
        replace(token, allowed_tenants=("tenant-a", "tenant-b")),
        replace(token, project_binding=None),
    )
    assert not any(is_consolidation_worker_execute_token(item, tenant_id="tenant-a") for item in rejected)


def test_job_requires_the_exact_materialized_request_plan() -> None:
    """Worker input carries only the exact Brain-bound request and evidence snapshot."""
    request = _request()
    run_id = uuid4()
    snapshot = _snapshot_for_job(request, run_id=run_id)

    assert _job(request, run_id=run_id, snapshot=snapshot).snapshot == snapshot
    with pytest.raises(ValidationError, match="evidence requires a snapshot"):
        _ = _job(request, run_id=run_id)
    with pytest.raises(ValidationError, match="plan_digest"):
        _ = _job(request, run_id=run_id, snapshot=snapshot, plan_digest="a" * 64)


def test_job_rejects_snapshot_outside_its_exact_owner_fence() -> None:
    """A Worker cannot receive evidence materialized for another owner or run."""
    request = _request()
    run_id = uuid4()
    snapshot = _snapshot_for_job(request, run_id=run_id)
    mismatched_snapshots = (
        snapshot.model_copy(update={"run_id": uuid4()}),
        snapshot.model_copy(update={"tenant_id": "tenant-b"}),
        snapshot.model_copy(update={"project_id": "project-b"}),
        snapshot.model_copy(update={"request_digest": "a" * 64}),
    )

    for mismatched_snapshot in mismatched_snapshots:
        with pytest.raises(ValidationError, match="snapshot"):
            _ = _job(request, run_id=run_id, snapshot=mismatched_snapshot)


def test_job_rejects_missing_or_extra_snapshot_evidence_refs() -> None:
    """A snapshot cannot silently omit or add evidence relative to the request plan."""
    request = _request(evidence_refs=(_request().evidence_refs[0], _request().evidence_refs[0]))
    run_id = uuid4()
    snapshot = _snapshot_for_job(request, run_id=run_id)
    missing_evidence = snapshot.model_copy(update={"entries": snapshot.entries[:1]})
    extra_evidence = snapshot.entries[0].model_copy(
        update={"evidence_ref": _request().evidence_refs[0]},
    )
    extra_snapshot = snapshot.model_copy(update={"entries": (*snapshot.entries, extra_evidence)})

    with pytest.raises(ValidationError, match="evidence_refs"):
        _ = _job(request, run_id=run_id, snapshot=missing_evidence)
    with pytest.raises(ValidationError, match="evidence_refs"):
        _ = _job(request, run_id=run_id, snapshot=extra_snapshot)


def test_empty_evidence_job_does_not_carry_a_snapshot() -> None:
    """Empty-evidence planning remains representable without Worker-visible evidence."""
    request = _request(evidence_refs=())
    run_id = uuid4()

    assert _job(request, run_id=run_id).snapshot is None
    with pytest.raises(ValidationError, match="empty-evidence request"):
        _ = _job(request, run_id=run_id, snapshot=_snapshot_for_job(_request(), run_id=run_id))


def test_explanation_is_read_only_and_keeps_terminal_receipts_exact() -> None:
    """The status DTO can explain a run without exposing a Worker side effect."""
    engram = ConsolidationEngramRef(
        engram_id=uuid4(),
        revision=1,
        source_hash="a" * 64,
        content_hash="b" * 64,
    )
    run = ConsolidationRun(
        run_id=uuid4(),
        operation_id=uuid4(),
        request_digest="c" * 64,
        status="committed",
        scope=SearchScope(mode="tenant"),
        engram=engram,
    )
    explanation = ConsolidationRunExplanation(run=run, next_action="none")

    assert decode_consolidation_run_explanation(encode_consolidation_run_explanation(explanation)) == explanation


def test_projection_failure_may_preserve_its_persisted_outcome() -> None:
    """Projection faults retain a separately persisted outcome when one exists."""
    engram = ConsolidationEngramRef(
        engram_id=uuid4(),
        revision=1,
        source_hash="a" * 64,
        content_hash="b" * 64,
    )

    run = ConsolidationRun(
        run_id=uuid4(),
        operation_id=uuid4(),
        request_digest="c" * 64,
        status="projection_failed",
        scope=SearchScope(mode="tenant"),
        engram=engram,
    )

    payload = run.model_dump()
    payload["projection"] = {
        "parent": engram.model_dump(mode="json"),
        "status": "fallback_used",
        "pin_state": "pin_degraded",
    }
    replayed = ConsolidationRun(**payload)
    assert replayed.projection is not None
    assert replayed.projection.parent == engram

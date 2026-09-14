"""Brain admission creates the only durable consolidation activity plan."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    ConsolidationEvidenceWindow,
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationWorkerResult,
)
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.search_cells import SearchScope
from services.brain.tests.engram_sqlite_test_support import source_managed_cell

from contextunity.brain.consolidation.admission import (
    initial_consolidation_run,
    select_consolidation_request,
)
from contextunity.brain.consolidation.worker_dispatch import WorkerDispatchReceipt
from contextunity.brain.core.config.main import ConsolidationConfig
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


class _EnabledWorker:
    """Minimal Worker port that admits planning without executing any activity."""

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        return tenant_id == "tenant-a" and project_id == "project-a"

    async def dispatch(
        self,
        *,
        tenant_id: str,
        project_id: str,
        job: ConsolidationJob,
    ) -> WorkerDispatchReceipt:
        _ = (tenant_id, project_id, job)
        raise AssertionError("admission must not dispatch an activity")

    async def get_task_status(
        self,
        *,
        tenant_id: str,
        project_id: str,
        workflow_id: str,
        job: ConsolidationJob,
    ) -> ConsolidationWorkerResult | None:
        _ = (tenant_id, project_id, workflow_id, job)
        raise AssertionError("admission must not query Worker status")


def _request(*, evidence: bool) -> ConsolidationRequest:
    """Create an authorized caller intent with optional evidence."""
    return ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="tenant"),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=uuid4()),) if evidence else (),
    )


@pytest.mark.asyncio
async def test_admission_persists_planned_or_no_change_lifecycle_without_worker_execution() -> None:
    """Brain creates all four slots only after both gates permit a non-empty plan."""
    worker = _EnabledWorker()
    settings = ConsolidationConfig(enabled=True)
    planned = await initial_consolidation_run(
        tenant_id="tenant-a",
        project_id="project-a",
        settings=settings,
        worker=worker,
        request=_request(evidence=True),
    )
    no_change = await initial_consolidation_run(
        tenant_id="tenant-a",
        project_id="project-a",
        settings=settings,
        worker=worker,
        request=_request(evidence=False),
    )

    assert planned.lifecycle is not None
    assert tuple(activity.slot_id for activity in planned.lifecycle.activities) == (
        "grouping",
        "support_contradiction",
        "draft",
        "quality",
    )
    assert all(activity.states == ("planned",) for activity in planned.lifecycle.activities)
    assert no_change.lifecycle is not None
    assert no_change.lifecycle.planning_state == "no_change"
    assert no_change.lifecycle.activities == ()


@pytest.mark.asyncio
async def test_brain_cell_selection_is_bounded_before_initial_planning(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Selection creates only bounded BrainCell references before initial planning."""
    store = SqliteBrainStore(str(tmp_path / "selection.sqlite3"))
    first_id = source_managed_cell(store, user_id="user-a", scope_path="project.alpha")
    second_id = source_managed_cell(store, user_id="user-a", scope_path="project.alpha")
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.alpha"),
        evidence_window=ConsolidationEvidenceWindow(max_candidates=1),
    )

    selected = await select_consolidation_request(
        subject=engram_subject,
        storage=store,
        request=request,
    )

    assert len(selected.evidence_refs) == 1
    reference = selected.evidence_refs[0]
    assert isinstance(reference, EngramEvidenceUuidRef)
    assert reference.kind == "brain_cell"
    assert str(reference.id) in {first_id, second_id}
    planned = await initial_consolidation_run(
        tenant_id="tenant-a",
        project_id="project-a",
        settings=ConsolidationConfig(enabled=True),
        worker=_EnabledWorker(),
        request=selected,
    )
    assert planned.status == "dispatch_pending"
    assert planned.request_digest == selected.canonical_digest()


@pytest.mark.asyncio
async def test_brain_cell_selection_fences_owner_scope_and_descendant_requests(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Only visible exact-scope Cells may become automatic evidence candidates."""
    store = SqliteBrainStore(str(tmp_path / "selection-fences.sqlite3"))
    selected_id = source_managed_cell(store, user_id="user-a", scope_path="project.alpha")
    source_managed_cell(store, user_id="other-user", scope_path="project.alpha")
    descendant_id = source_managed_cell(store, user_id="user-a", scope_path="project.beta")
    exact_request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.alpha"),
        evidence_window=ConsolidationEvidenceWindow(max_candidates=8),
    )

    exact_selected = await select_consolidation_request(
        subject=engram_subject,
        storage=store,
        request=exact_request,
    )

    assert exact_selected.evidence_refs == (
        EngramEvidenceUuidRef(kind="brain_cell", id=UUID(selected_id)),
    )
    descendant_selected = await select_consolidation_request(
        subject=engram_subject,
        storage=store,
        request=ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="descendants", path="project", max_depth=2),
        ),
    )
    assert descendant_selected.evidence_refs == tuple(
        sorted(
            (
                EngramEvidenceUuidRef(kind="brain_cell", id=UUID(selected_id)),
                EngramEvidenceUuidRef(kind="brain_cell", id=UUID(descendant_id)),
            ),
            key=lambda reference: str(reference.id),
        )
    )

    no_candidate_request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.unavailable"),
    )
    no_candidate_selected = await select_consolidation_request(
        subject=engram_subject,
        storage=store,
        request=no_candidate_request,
    )
    no_change = await initial_consolidation_run(
        tenant_id="tenant-a",
        project_id="project-a",
        settings=ConsolidationConfig(enabled=True),
        worker=_EnabledWorker(),
        request=no_candidate_selected,
    )
    assert no_change.status == "no_change"
    assert no_change.reason == "no_evidence"

    tenant_store = SqliteBrainStore(str(tmp_path / "selection-tenant.sqlite3"))
    await tenant_store.upsert_cell(
        tenant_id="tenant-b",
        cell_id=str(uuid4()),
        user_id=None,
        cell_kind="chunk",
        content="other tenant candidate",
        source_type="manual",
        scope_path="project.alpha",
        visibility="tenant",
    )
    tenant_selected = await select_consolidation_request(
        subject=engram_subject,
        storage=tenant_store,
        request=ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant")),
    )
    assert tenant_selected.evidence_refs == ()

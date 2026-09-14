"""Real SQLite proof for automatic BrainDreamer evidence-union planning."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    ConsolidationEvidenceWindow,
    ConsolidationRequest,
    ConsolidationRun,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramEvidenceSnapshotPin,
    EngramEvidenceUuidRef,
    EngramKind,
    engram_evidence_identity,
)
from contextunity.core.search_cells import SearchScope
from services.brain.tests.engram_sqlite_test_support import (
    seed_current_cell_edge,
    seed_full_union_owner_evidence,
    source_managed_cell,
)

from contextunity.brain.consolidation.admission import select_consolidation_request
from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _request(*, max_candidates: int = 16) -> ConsolidationRequest:
    return ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.memory"),
        evidence_window=ConsolidationEvidenceWindow(max_candidates=max_candidates),
    )


async def _selected(
    store: SqliteBrainStore, subject: EngramVerifiedSubject, *, max_candidates: int = 16
) -> ConsolidationRequest:
    return await select_consolidation_request(
        subject=subject, storage=store, request=_request(max_candidates=max_candidates)
    )


async def _materialize(
    store: SqliteBrainStore, subject: EngramVerifiedSubject, request: ConsolidationRequest
) -> None:
    """Run the production snapshot resolver for one already-selected request."""
    run = ConsolidationRun(
        run_id=uuid4(),
        operation_id=request.operation_id,
        request_digest=request.canonical_digest(),
        status="dispatch_pending",
        scope=request.scope,
    )
    await store.materialize_consolidation_evidence_snapshot(
        subject=subject,
        run=StoredConsolidationRun(
            tenant_id="tenant-a", user_id="user-a", project_id="project-a", request=request, run=run
        ),
        snapshot_id=uuid4(),
    )


@pytest.mark.asyncio
async def test_automatic_selection_returns_the_full_deterministic_bounded_union(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Every supported owner family contributes only current owner-visible evidence."""
    store = SqliteBrainStore(str(tmp_path / "full-union.sqlite3"))
    source_cell_id = source_managed_cell(store, user_id="user-a", scope_path="project.memory")
    target_cell_id = source_managed_cell(store, user_id="user-a", scope_path="project.memory")
    seed_current_cell_edge(store, source_cell_id=source_cell_id, target_cell_id=target_cell_id)
    with store.get_sqlite_connection() as db:
        trace_id = str(seed_full_union_owner_evidence(db).trace_id)
        foreign_trace_id = str(uuid4())
        db.execute(
            "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, payload_digest, "
            "terminal_status, metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                foreign_trace_id,
                "tenant-a",
                "agent-a",
                "other-user",
                str(uuid4()),
                "a" * 64,
                "succeeded",
                '{"project_id":"project-a"}',
                '{"outcome":"foreign"}',
            ),
        )
    source_managed_cell(store, user_id="user-a", scope_path="project.other")
    source_managed_cell(store, user_id="other-user", scope_path="project.memory")

    selected = await _selected(store, engram_subject)
    repeated = await _selected(store, engram_subject)
    identities = tuple(engram_evidence_identity(reference) for reference in selected.evidence_refs)

    assert repeated.evidence_refs == selected.evidence_refs
    assert identities == tuple(sorted(identities))
    assert {reference.kind for reference in selected.evidence_refs} == {
        "brain_cell",
        "cell_edge_revision",
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
        "execution_trace_artifact",
    }
    assert all(foreign_trace_id not in identity for identity in identities)
    assert trace_id in {identity[1] for identity in identities if identity[0] == "execution_trace"}

    bounded = await _selected(store, engram_subject, max_candidates=4)
    assert bounded.evidence_refs == selected.evidence_refs[:4]


@pytest.mark.asyncio
async def test_explicit_evidence_is_preserved_but_snapshot_rejects_foreign_and_out_of_scope_rows(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Automatic planning never silently filters caller-supplied evidence identity."""
    store = SqliteBrainStore(str(tmp_path / "explicit-fences.sqlite3"))
    foreign_owner = source_managed_cell(store, user_id="other-user", scope_path="project.memory")
    out_of_scope = source_managed_cell(store, user_id="user-a", scope_path="project.other")
    foreign_tenant = await store.upsert_cell(
        tenant_id="tenant-b",
        cell_id=str(uuid4()),
        user_id=None,
        cell_kind="chunk",
        content="foreign tenant",
        source_type="manual",
        scope_path="project.memory",
        visibility="tenant",
    )
    for cell_id in (foreign_owner, out_of_scope, str(foreign_tenant["id"])):
        request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="exact", path="project.memory"),
            evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(cell_id)),),
        )
        assert (
            await select_consolidation_request(
                subject=engram_subject, storage=store, request=request
            )
            is request
        )
        with pytest.raises(BrainValidationError):
            await _materialize(store, engram_subject, request)


@pytest.mark.asyncio
async def test_automatic_union_snapshot_pins_are_revalidated_by_curator(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A selected union never permits a later mutable owner change to reach Engram commit."""
    store = SqliteBrainStore(str(tmp_path / "full-union-pins.sqlite3"))
    source_cell_id = source_managed_cell(store, user_id="user-a", scope_path="project.memory")
    target_cell_id = source_managed_cell(store, user_id="user-a", scope_path="project.memory")
    seed_current_cell_edge(store, source_cell_id=source_cell_id, target_cell_id=target_cell_id)
    with store.get_sqlite_connection() as db:
        trace_id = str(seed_full_union_owner_evidence(db).trace_id)
    request = await _selected(store, engram_subject)
    run = ConsolidationRun(
        run_id=uuid4(),
        operation_id=request.operation_id,
        request_digest=request.canonical_digest(),
        status="dispatch_pending",
        scope=request.scope,
    )
    record = StoredConsolidationRun(
        tenant_id="tenant-a", user_id="user-a", project_id="project-a", request=request, run=run
    )
    snapshot = await store.materialize_consolidation_evidence_snapshot(
        subject=engram_subject, run=record, snapshot_id=uuid4()
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE execution_traces SET payload_digest = ? WHERE id = ?", ("b" * 64, trace_id)
        )
    command = EngramCommand(
        operation_id=request.operation_id,
        markdown="# Selected full union",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=tuple(
            reference.id for reference in request.evidence_refs if reference.kind == "brain_cell"
        ),
        evidence_refs=request.evidence_refs,
        submitted_confidence=request.submitted_confidence,
        target_scope=request.scope,
        expected_evidence_pins=tuple(
            EngramEvidenceSnapshotPin(
                evidence_ref=entry.evidence_ref, source_hash=entry.source_hash
            )
            for entry in snapshot.entries
        ),
    )

    with pytest.raises(BrainValidationError, match="expected snapshot pin"):
        await store.curate_engram(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command,
        )
    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0] == 0

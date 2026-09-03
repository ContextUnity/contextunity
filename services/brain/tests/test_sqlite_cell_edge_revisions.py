"""SQLite immutable CellEdge head/revision storage tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    UuidCellEdgeEvidenceRef,
)

from contextunity.brain.storage.sqlite.store import SqliteBrainStore


@pytest.mark.asyncio
async def test_revise_opposes_with_invalid_successor_returns_typed_fault(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )
    evidence_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_id)
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id,
                    relation=CellRelation.OPPOSES,
                    weight=0.5,
                    evidence_refs=(evidence_ref,),
                    review=CellEdgeReviewInput(review_state="reviewed", review_ref=evidence_ref),
                ),
            ),
        ),
    )
    edge = created.items[0].edge
    assert edge is not None

    rejected = await store.revise_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=edge.edge_id,
                    expected_revision_id=edge.revision_id,
                    weight=0.75,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )

    assert rejected.decision == "rejected"
    assert rejected.items[0].fault is not None
    assert rejected.items[0].fault.code is CellEdgeFaultCode.INVALID_PAYLOAD


@pytest.mark.asyncio
async def test_revise_rechecks_current_relation_policy_at_the_storage_commit_boundary(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    edge = created.items[0].edge
    assert edge is not None

    rejected = await store.revise_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        allowed_relations=(CellRelation.CAUSES,),
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=edge.edge_id,
                    expected_revision_id=edge.revision_id,
                    weight=0.75,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )

    assert rejected.items[0].fault is not None
    assert rejected.items[0].fault.code is CellEdgeFaultCode.INVALID_RELATION


@pytest.mark.asyncio
async def test_revise_closes_corrupt_persisted_relation(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    edge = created.items[0].edge
    assert edge is not None
    with sqlite3.connect(tmp_path / "brain.sqlite3") as db:
        db.execute(
            "UPDATE cell_edge_revisions SET relation = 'BROKEN' "
            "WHERE tenant_id = ? AND edge_id = ? AND revision_id = ?",
            ("tenant-a", str(edge.edge_id), str(edge.revision_id)),
        )
        db.commit()

    rejected = await store.revise_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=edge.edge_id,
                    expected_revision_id=edge.revision_id,
                    weight=0.75,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )

    assert rejected.decision == "rejected"
    assert rejected.items[0].fault is not None
    assert rejected.items[0].fault.code is CellEdgeFaultCode.BACKEND_UNAVAILABLE


@pytest.mark.asyncio
async def test_revise_checks_endpoint_visibility_before_evidence(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
            visibility="private" if cell_id == source_id else "tenant",
            user_id="owner-a" if cell_id == source_id else None,
        )
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id="owner-a",
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    edge = created.items[0].edge
    assert edge is not None
    rejected = await store.revise_cell_edges(
        tenant_id="tenant-a",
        user_id="owner-b",
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=edge.edge_id,
                    expected_revision_id=edge.revision_id,
                    weight=0.75,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )

    assert rejected.items[0].fault is not None
    assert rejected.items[0].fault.code is CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE


@pytest.mark.asyncio
async def test_storage_reports_each_prewrite_batch_fault(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    review = CellEdgeReviewInput(review_state="not_required")
    create = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=tuple(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=uuid4(),
                    target_cell_id=uuid4(),
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=review,
                )
                for _ in range(2)
            ),
        ),
    )
    revise = await store.revise_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=tuple(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=uuid4(),
                    expected_revision_id=uuid4(),
                    weight=0.5,
                    evidence_refs=(),
                    review=review,
                )
                for _ in range(2)
            ),
        ),
    )

    assert create.decision == "rejected"
    assert [item.fault.code for item in create.items if item.fault is not None] == [
        CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,
        CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,
    ]
    assert revise.decision == "rejected"
    assert [item.fault.code for item in revise.items if item.fault is not None] == [
        CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,
        CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,
    ]
    with sqlite3.connect(tmp_path / "brain.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM cell_edges").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM cell_edge_revisions").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM cell_edge_commands").fetchone() == (0,)


@pytest.mark.asyncio
async def test_evidence_lookup_is_tenant_scoped_and_non_oracular(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    cell_id = uuid4()
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(cell_id),
        cell_kind="concept",
        content="evidence",
        source_type="test",
        scope_path="project.edges",
    )

    assert await store.validate_cell_edge_evidence(
        tenant_id="tenant-a",
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=cell_id),),
    )
    assert not await store.validate_cell_edge_evidence(
        tenant_id="tenant-b",
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=cell_id),),
    )
    assert not await store.validate_cell_edge_evidence(
        tenant_id="tenant-a",
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_synapse", id=cell_id),),
    )

    private_cell_id = uuid4()
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(private_cell_id),
        cell_kind="concept",
        content="private evidence",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="user-a",
    )
    private_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=private_cell_id)
    assert await store.validate_cell_edge_evidence(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id=None,
        refs=(private_ref,),
    )
    assert not await store.validate_cell_edge_evidence(
        tenant_id="tenant-a",
        user_id="user-b",
        project_id=None,
        refs=(private_ref,),
    )

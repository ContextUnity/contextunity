"""SQLite immutable CellEdge head/revision storage tests."""

from __future__ import annotations

import multiprocessing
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
    TraverseCellGraphInput,
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.search_cells import SearchScope
from services.brain.tests.sqlite_cell_edge_test_support import (
    ConcurrentReviseWorkerFailure,
    run_concurrent_revise_worker,
)

from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


@pytest.mark.asyncio
async def test_commit_boundary_revalidates_evidence_before_create(tmp_path: Path) -> None:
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
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()),),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )

    result = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        project_id="project-a",
        request=request,
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.INVALID_EVIDENCE_REF
    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM cell_edges").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM cell_edge_revisions").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM cell_edge_commands").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_create_persists_logical_head_and_initial_immutable_revision(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = uuid4()
    target_id = uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )

    create = CreateCellEdgesInput(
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
    )
    result = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=create,
    )

    assert result.decision == "applied"
    assert result.items[0].status == "created"
    assert result.items[0].edge is not None
    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM cell_edges").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM cell_edge_revisions").fetchone()[0] == 1

    replay = await store.create_cell_edges(tenant_id="tenant-a", user_id=None, request=create)
    assert replay.items[0].status == "no_change"
    edge = result.items[0].edge
    assert edge is not None
    revised = await store.revise_cell_edges(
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
    assert revised.items[0].status == "revised"
    current = revised.items[0].edge
    assert current is not None
    assert current.revision_id != edge.revision_id
    stale = await store.revise_cell_edges(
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
                    weight=0.25,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert stale.decision == "rejected"
    assert stale.items[0].fault is not None
    assert stale.items[0].fault.code == "revision_conflict"

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="test-principal",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="descendants", path="project", max_depth=2),
        ),
        request=TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(source_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="descendants", path="project", max_depth=2),
            max_hops=2,
            limit=10,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )
    assert len(traversal.edges) == 1
    assert {node.cell_id for node in traversal.nodes} == {source_id, target_id}
    assert all(node.display_label is None for node in traversal.nodes)
    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM cell_edge_revisions").fetchone()[0] == 2


@pytest.mark.asyncio
async def test_cross_process_sqlite_stale_revise_is_rejected_with_typed_conflict(
    tmp_path: Path,
) -> None:
    db_path = str(tmp_path / "brain.sqlite3")
    first_store = SqliteBrainStore(db_path=db_path, vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await first_store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )
    created = await first_store.create_cell_edges(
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
    initial = created.items[0].edge
    assert initial is not None

    process_context = multiprocessing.get_context("spawn")
    release = process_context.Event()
    ready = process_context.Event()
    receive, send = process_context.Pipe(duplex=False)
    process = process_context.Process(
        target=run_concurrent_revise_worker,
        kwargs={
            "db_path": db_path,
            "edge_id": initial.edge_id,
            "revision_id": initial.revision_id,
            "weight": 0.7,
            "ready": ready,
            "release": release,
            "result_connection": send,
        },
    )
    process_started = False
    try:
        process.start()
        process_started = True
        send.close()
        if not ready.wait(timeout=2):
            process.join(timeout=2)
            if receive.poll():
                startup = receive.recv()
                if isinstance(startup, ConcurrentReviseWorkerFailure):
                    pytest.fail(f"child {startup.phase} failure: {startup.detail}")
            pytest.fail(f"child did not signal readiness (exitcode={process.exitcode})")
        first = await first_store.revise_cell_edges(
            tenant_id="tenant-a",
            user_id=None,
            allowed_relations=(CellRelation.SUPPORTS,),
            request=ReviseCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    ReviseCellEdgeMutation(
                        command_id=uuid4(),
                        edge_id=initial.edge_id,
                        expected_revision_id=initial.revision_id,
                        weight=0.6,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            ),
        )
        assert first.decision == "applied"
        release.set()
        assert receive.poll(timeout=2)
        second = receive.recv()
        if isinstance(second, ConcurrentReviseWorkerFailure):
            pytest.fail(f"child {second.phase} failure: {second.detail}")
        assert second.decision == "rejected"
        assert second.items[0].fault is not None
        assert second.items[0].fault.code is CellEdgeFaultCode.REVISION_CONFLICT
        process.join(timeout=2)
        assert process.exitcode == 0
    finally:
        release.set()
        if process_started:
            process.join(timeout=2)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
        receive.close()
        send.close()

    with first_store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM cell_edge_revisions").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM cell_edge_commands").fetchone()[0] == 2

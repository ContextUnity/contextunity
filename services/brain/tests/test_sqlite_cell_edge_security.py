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
    TraverseCellGraphInput,
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


@pytest.mark.asyncio
async def test_traversal_does_not_disclose_private_evidence_refs(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, target_id, evidence_id = uuid4(), uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(evidence_id),
        cell_kind="concept",
        content="private evidence",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="user-a",
    )
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id="user-a",
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=evidence_id),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert created.decision == "applied"

    traversal = await store.traverse_cell_graph(
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="reader-b",
            user_id="user-b",
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        project_id=None,
        request=TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(source_id,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=10,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert traversal.edges == ()
    assert {node.cell_id for node in traversal.nodes} == {source_id}


@pytest.mark.asyncio
async def test_limit_probe_keeps_evidence_rejection_after_sql_hit(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    root_id, frontier_id, target_id, evidence_id = (uuid4() for _ in range(4))
    for cell_id in (root_id, frontier_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="safe",
            source_type="test",
            scope_path="project.edges",
        )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(evidence_id),
        cell_kind="concept",
        content="private evidence",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="owner",
    )
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id="owner",
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=root_id,
                    target_cell_id=frontier_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=frontier_id,
                    target_cell_id=target_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=evidence_id),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert created.decision == "applied"
    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        request=TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(root_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=2,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )
    assert [(edge.source_cell_id, edge.target_cell_id) for edge in traversal.edges] == [
        (root_id, frontier_id)
    ]
    assert {node.cell_id for node in traversal.nodes} == {root_id, frontier_id}
    assert traversal.truncated is False


@pytest.mark.asyncio
async def test_traversal_translates_corrupt_projection_to_data_contract_error(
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
    assert created.decision == "applied"
    with sqlite3.connect(tmp_path / "brain.sqlite3") as db:
        db.execute("UPDATE cell_edge_revisions SET evidence_refs = 'not-json'")
        db.commit()

    with pytest.raises(BrainCellDataContractError):
        await store.traverse_cell_graph(
            authorized_scope=AuthorizedSearchScope(
                tenant_id="tenant-a",
                principal_id="reader",
                user_id=None,
                effective_permissions=("brain:read",),
                scope=SearchScope(mode="tenant"),
            ),
            project_id=None,
            request=TraverseCellGraphInput(
                tenant_id="tenant-a",
                entrypoint_ids=(source_id,),
                scope=SearchScope(mode="tenant"),
                max_hops=1,
                limit=10,
            ),
            allowed_relations=(CellRelation.SUPPORTS,),
        )


@pytest.mark.asyncio
async def test_command_replay_rejects_corrupted_canonical_ledger_bytes(tmp_path: Path) -> None:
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
                evidence_refs=(),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )
    created = await store.create_cell_edges(tenant_id="tenant-a", user_id=None, request=request)
    assert created.decision == "applied"
    with sqlite3.connect(tmp_path / "brain.sqlite3") as db:
        db.execute(
            "UPDATE cell_edge_commands SET canonical_payload_bytes = ? "
            "WHERE tenant_id = ? AND command_id = ?",
            (b"corrupted", "tenant-a", str(request.mutations[0].command_id)),
        )
        db.commit()

    replay = await store.create_cell_edges(tenant_id="tenant-a", user_id=None, request=request)

    assert replay.decision == "rejected"
    assert replay.items[0].fault is not None
    assert replay.items[0].fault.code is CellEdgeFaultCode.INVALID_PAYLOAD

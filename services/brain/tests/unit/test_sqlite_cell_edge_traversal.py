"""SQLite immutable CellEdge head/revision storage tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.search_cells import SearchScope

import contextunity.brain.storage.sqlite._cell_edges_traversal as sqlite_cell_edges_module
from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


@pytest.mark.asyncio
async def test_outgoing_limit_is_applied_after_sql_authorization_filters(tmp_path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, private_target_id, allowed_target_id = (str(uuid4()) for _ in range(3))
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=source_id,
        cell_kind="concept",
        content="source",
        source_type="test",
        scope_path="project.edges",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=private_target_id,
        cell_kind="concept",
        content="private target",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="user-a",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=allowed_target_id,
        cell_kind="concept",
        content="allowed target",
        source_type="test",
        scope_path="project.edges",
    )
    for target_id in (private_target_id, allowed_target_id):
        result = await store.create_cell_edges(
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
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            ),
        )
        assert result.decision == "applied"

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="test-principal",
            user_id="user-b",
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="exact", path="project.edges"),
        ),
        request=TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(source_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="exact", path="project.edges"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert len(traversal.edges) == 1
    assert traversal.edges[0].target_cell_id == UUID(allowed_target_id)
    assert traversal.truncated is False


@pytest.mark.asyncio
async def test_truncated_traversal_keeps_both_nodes_for_every_returned_edge(tmp_path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = str(uuid4())
    target_ids = (str(uuid4()), str(uuid4()))
    for cell_id in (source_id, *target_ids):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
            cell_kind="concept",
            content=cell_id,
            source_type="test",
            scope_path="project.edges",
        )
    for target_id in target_ids:
        result = await store.create_cell_edges(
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
        assert result.decision == "applied"

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="test-principal",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        request=TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(source_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert traversal.truncated is True
    node_ids = {node.cell_id for node in traversal.nodes}
    assert len(traversal.edges) == 1
    assert {
        traversal.edges[0].source_cell_id,
        traversal.edges[0].target_cell_id,
    } <= node_ids


@pytest.mark.asyncio
async def test_traversal_fails_closed_at_candidate_work_budget(
    tmp_path,
    monkeypatch,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = str(uuid4())
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=source_id,
        cell_kind="concept",
        content="source",
        source_type="test",
        scope_path="project.edges",
    )
    monkeypatch.setattr(
        sqlite_cell_edges_module,
        "CELL_EDGE_MAX_TRAVERSAL_RESULTS",
        1,
    )
    monkeypatch.setattr(
        store,
        "_load_outgoing_current_edges",
        lambda *_args, **_kwargs: [{"edge_id": str(uuid4())}, {"edge_id": str(uuid4())}],
    )

    with pytest.raises(BrainStorageError, match="candidate budget"):
        await store.traverse_cell_graph(
            project_id=None,
            authorized_scope=AuthorizedSearchScope(
                tenant_id="tenant-a",
                principal_id="test-principal",
                user_id=None,
                effective_permissions=("brain:read",),
                scope=SearchScope(mode="tenant"),
            ),
            request=TraverseCellGraphInput(
                tenant_id="tenant-a",
                entrypoint_ids=(source_id,),
                relations=(CellRelation.SUPPORTS,),
                scope=SearchScope(mode="tenant"),
                max_hops=1,
                limit=1,
            ),
            allowed_relations=(CellRelation.SUPPORTS,),
        )


@pytest.mark.asyncio
async def test_traversal_projects_endpoint_nodes_without_follow_up_node_queries(
    tmp_path,
    monkeypatch,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = str(uuid4())
    target_ids = [str(uuid4()) for _ in range(100)]
    for cell_id in (source_id, *target_ids):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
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
            mutations=tuple(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                )
                for target_id in target_ids
            ),
        ),
    )
    assert created.decision == "applied"

    load_calls = 0
    original_load = store._load_authorized_nodes

    def counted_load(*args, **kwargs):
        nonlocal load_calls
        load_calls += 1
        return original_load(*args, **kwargs)

    monkeypatch.setattr(store, "_load_authorized_nodes", counted_load)
    traversal = await store.traverse_cell_graph(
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
            entrypoint_ids=(UUID(source_id),),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=100,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert len(traversal.edges) == 100
    assert len(traversal.nodes) == 101
    assert load_calls == 1

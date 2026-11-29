"""SQLite immutable CellEdge head/revision storage tests."""

from __future__ import annotations

import sqlite3
import types
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.search_cells import CellVisibility, SearchScope

import contextunity.brain.storage.sqlite._cell_edges_mutations as sqlite_cell_edges_mutations
import contextunity.brain.storage.sqlite._cell_edges_traversal as sqlite_cell_edges_module
import contextunity.brain.storage.sqlite.connection as sqlite_connection
from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite.store import SqliteBrainStore

_TENANT_VISIBILITY: CellVisibility = "tenant"
_PRIVATE_VISIBILITY: CellVisibility = "private"


@pytest.mark.asyncio
async def test_outgoing_limit_is_applied_after_sql_authorization_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, private_target_id, allowed_target_id = (uuid4() for _ in range(3))
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(source_id),
        cell_kind="concept",
        content="source",
        source_type="test",
        scope_path="project.edges",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(private_target_id),
        cell_kind="concept",
        content="private target",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="user-a",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(allowed_target_id),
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

    vector_loads: list[sqlite3.Connection] = []

    def _load_vector(db: sqlite3.Connection) -> None:
        vector_loads.append(db)

    monkeypatch.setattr(
        sqlite_connection, "_sqlite_vec_module", types.SimpleNamespace(load=_load_vector)
    )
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
    assert vector_loads == []
    assert traversal.edges[0].target_cell_id == allowed_target_id
    assert traversal.truncated is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("visibility", "user_id", "truncated"),
    (
        (_TENANT_VISIBILITY, None, True),
        (_PRIVATE_VISIBILITY, "user-a", False),
    ),
)
async def test_limit_probe_preserves_target_endpoint_policy(
    tmp_path: Path,
    visibility: CellVisibility,
    user_id: str | None,
    truncated: bool,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    root_id, frontier_id, target_id = (uuid4() for _ in range(3))
    for cell_id in (root_id, frontier_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="cell",
            source_type="test",
            scope_path="project.edges",
        )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(target_id),
        cell_kind="concept",
        content="target",
        source_type="test",
        scope_path="project.edges",
        visibility=visibility,
        user_id=user_id,
    )
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id="user-a",
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=tuple(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_id_,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                )
                for source_id, target_id_ in ((root_id, frontier_id), (frontier_id, target_id))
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
    assert [edge.source_cell_id for edge in traversal.edges] == [root_id]
    assert [edge.target_cell_id for edge in traversal.edges] == [frontier_id]
    assert {node.cell_id for node in traversal.nodes} == {root_id, frontier_id}
    assert traversal.truncated is truncated


@pytest.mark.asyncio
async def test_truncated_traversal_keeps_both_nodes_for_every_returned_edge(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = uuid4()
    target_ids = (uuid4(), uuid4())
    for cell_id in (source_id, *target_ids):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content=str(cell_id),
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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = uuid4()
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(source_id),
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
    target_ids = (uuid4(), uuid4())
    for cell_id in target_ids:
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="target",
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
async def test_traversal_excludes_replaced_source_managed_target(tmp_path: Path) -> None:
    """A current edge cannot expose an endpoint from a superseded source revision."""
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    tenant_id = "tenant-a"
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")

    async def apply_source(*, source_key: str, expected_revision_id: UUID | None, content: str):
        return await store.apply_cell_source_command(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                expected_revision_id=expected_revision_id,
                source=CellSourceRef(
                    source_key=source_key,
                    source_uri=f"source://{source_key}",
                    kind="knowledge",
                ),
                scope_path="graph.currentness",
                visibility="tenant",
                normalization_profile=profile,
                records=(
                    CellSourceRecord(
                        record_key="root",
                        search_text=content,
                        title=f"{source_key}.md",
                        payload={"filename": f"{source_key}.md"},
                    ),
                ),
            ),
            producer_source_type="manual",
        )

    source = await apply_source(
        source_key="graph-source", expected_revision_id=None, content="source"
    )
    target_key = "graph-target"
    target = await apply_source(source_key=target_key, expected_revision_id=None, content="target")
    with store.get_sqlite_connection() as db:
        source_cell = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?",
            (str(source.revision_id),),
        ).fetchone()
        target_cell = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?",
            (str(target.revision_id),),
        ).fetchone()
    assert source_cell is not None
    assert target_cell is not None
    root_id = uuid4()
    await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=str(root_id),
        cell_kind="concept",
        content="root",
        source_type="manual",
        scope_path="graph.currentness",
    )
    created = await store.create_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=root_id,
                    target_cell_id=UUID(str(source_cell["id"])),
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=UUID(str(source_cell["id"])),
                    target_cell_id=UUID(str(target_cell["id"])),
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert created.decision == "applied"

    replaced = await apply_source(
        source_key=target_key,
        expected_revision_id=target.revision_id,
        content="replacement target",
    )
    assert source.outcome == target.outcome == "created"

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        request=TraverseCellGraphInput(
            tenant_id=tenant_id,
            entrypoint_ids=(root_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=2,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert replaced.outcome == "replaced"
    assert [(edge.source_cell_id, edge.target_cell_id) for edge in traversal.edges] == [
        (root_id, UUID(str(source_cell["id"])))
    ]
    assert {node.cell_id for node in traversal.nodes} == {
        root_id,
        UUID(str(source_cell["id"])),
    }
    assert traversal.truncated is False


@pytest.mark.asyncio
async def test_traversal_keeps_edge_id_order(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id = uuid4()
    target_ids = tuple(uuid4() for _ in range(3))
    for cell_id in (source_id, *target_ids):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content=str(cell_id),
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
            entrypoint_ids=(source_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=3,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )
    all_ids = [str(edge.edge_id) for edge in traversal.edges]
    assert len(all_ids) == 3
    assert all_ids == sorted(all_ids)
    assert traversal.truncated is False


def test_existing_v1_file_gains_missing_traversal_indexes(tmp_path: Path) -> None:
    path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with store.get_sqlite_connection() as db:
        db.execute("DROP INDEX idx_cell_edges_source_relation_edge")
        db.execute("DROP INDEX idx_cell_edges_tenant_relation_edge_source")
        db.execute("DROP INDEX idx_graph_enrichment_batch_cells_cell")
    reopened = SqliteBrainStore(db_path=str(path), vector_dim=8)
    with reopened.get_sqlite_connection() as db:
        names = {
            str(row[0]) for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")
        }
    assert "idx_cell_edges_source_relation_edge" in names
    assert "idx_cell_edges_tenant_relation_edge_source" in names
    assert "idx_graph_enrichment_batch_cells_cell" in names


@pytest.mark.asyncio
async def test_limit_probe_honors_non_null_cursor_and_candidate_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    source_id, evidence_id, *target_ids = (uuid4() for _ in range(6))
    for cell_id in (source_id, target_ids[0], target_ids[1], target_ids[3]):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="visible",
            source_type="test",
            scope_path="project.edges",
        )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(target_ids[2]),
        cell_kind="concept",
        content="private target",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="owner",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(evidence_id),
        cell_kind="concept",
        content="private",
        source_type="test",
        scope_path="project.edges",
        visibility="private",
        user_id="owner",
    )
    identifiers = iter(
        (
            UUID(int=1),
            UUID(int=101),
            UUID(int=2),
            UUID(int=102),
            UUID(int=3),
            UUID(int=103),
            UUID(int=4),
            UUID(int=104),
        )
    )
    monkeypatch.setattr(sqlite_cell_edges_mutations, "uuid4", lambda: next(identifiers))
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id="owner",
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_id,
                    target_cell_id=target_ids[0],
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=evidence_id),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
                *tuple(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=source_id,
                        target_cell_id=target_id,
                        relation=CellRelation.SUPPORTS,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    )
                    for target_id in target_ids[1:]
                ),
            ),
        ),
    )
    assert created.decision == "applied"
    request = TraverseCellGraphInput(
        tenant_id="tenant-a",
        entrypoint_ids=(source_id,),
        relations=(CellRelation.SUPPORTS,),
        scope=SearchScope(mode="tenant"),
        max_hops=1,
        limit=1,
    )
    reader = AuthorizedSearchScope(
        tenant_id="tenant-a",
        principal_id="reader",
        user_id=None,
        effective_permissions=("brain:read",),
        scope=SearchScope(mode="tenant"),
    )
    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=reader,
        request=request,
        allowed_relations=(CellRelation.SUPPORTS,),
    )
    assert [edge.edge_id for edge in traversal.edges] == [UUID(int=2)]
    assert {node.cell_id for node in traversal.nodes} == {source_id, target_ids[1]}
    assert traversal.truncated is True
    monkeypatch.setattr(sqlite_cell_edges_module, "CELL_EDGE_MAX_TRAVERSAL_RESULTS", 2)
    with pytest.raises(BrainStorageError, match="candidate budget"):
        await store.traverse_cell_graph(
            project_id=None,
            authorized_scope=reader,
            request=request,
            allowed_relations=(CellRelation.SUPPORTS,),
        )

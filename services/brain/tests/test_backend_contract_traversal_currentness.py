"""Backend contract behavior tests."""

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
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_traversal_excludes_replaced_source_managed_target(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")

    async def apply_source(
        *,
        source_key: str,
        scope_path: str,
        expected_revision_id: UUID | None,
        content: str,
    ) -> CellSourceResult:
        return await store.apply_cell_source_command(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                expected_revision_id=expected_revision_id,
                source=KnowledgeSourceRef(source_key=source_key),
                scope_path=scope_path,
                visibility="tenant",
                normalization_profile=profile,
                records=(
                    CellSourceRecord(
                        record_key="root",
                        search_text=content,
                        presentation=KnowledgePresentation(filename=f"{source_key}.md"),
                    ),
                ),
            ),
            producer_source_type="manual",
        )

    source_scope = "graph.currentness.source"
    target_scope = "graph.currentness.target"
    source_cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="concept",
        content="source endpoint",
        source_type="manual",
        scope_path=source_scope,
    )
    target = await apply_source(
        source_key="currentness-edge-target",
        scope_path=target_scope,
        expected_revision_id=None,
        content="target endpoint",
    )
    target_cells = await store.query_cells(tenant_id=tenant_id, scope_path=target_scope)
    assert len(target_cells) == 1
    source_cell_id = UUID(str(source_cell["id"]))
    target_cell_id = UUID(str(target_cells[0]["id"]))
    if isinstance(store, PostgresBrainStore):
        edge_id = uuid4()
        edge_revision_id = uuid4()
        async with await store.tenant_connection(tenant_id) as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO cell_edge_revisions (
                        tenant_id, edge_id, revision_id, revision_number,
                        source_cell_id, target_cell_id, relation, weight,
                        evidence_refs, review, origin, content_hash
                    ) VALUES (
                        %(tenant_id)s, %(edge_id)s, %(revision_id)s, 1,
                        %(source_cell_id)s, %(target_cell_id)s, %(relation)s, 0.5,
                        '[]'::jsonb, '{"review_state":"not_required","review_ref":null}'::jsonb,
                        'api', %(content_hash)s
                    )
                    """,
                    {
                        "tenant_id": tenant_id,
                        "edge_id": str(edge_id),
                        "revision_id": str(edge_revision_id),
                        "source_cell_id": str(source_cell_id),
                        "target_cell_id": str(target_cell_id),
                        "relation": CellRelation.SUPPORTS.value,
                        "content_hash": "sha256:" + "0" * 64,
                    },
                )
                await conn.execute(
                    """
                    INSERT INTO cell_edges (
                        tenant_id, edge_id, source_cell_id, target_cell_id,
                        relation, current_revision_id
                    ) VALUES (
                        %(tenant_id)s, %(edge_id)s, %(source_cell_id)s, %(target_cell_id)s,
                        %(relation)s, %(revision_id)s
                    )
                    """,
                    {
                        "tenant_id": tenant_id,
                        "edge_id": str(edge_id),
                        "source_cell_id": str(source_cell_id),
                        "target_cell_id": str(target_cell_id),
                        "relation": CellRelation.SUPPORTS.value,
                        "revision_id": str(edge_revision_id),
                    },
                )
    else:
        created = await store.create_cell_edges(
            tenant_id=tenant_id,
            user_id=None,
            request=CreateCellEdgesInput(
                tenant_id=tenant_id,
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=source_cell_id,
                        target_cell_id=target_cell_id,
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
        source_key="currentness-edge-target",
        scope_path=target_scope,
        expected_revision_id=target.revision_id,
        content="replacement target endpoint",
    )
    assert target.outcome == "created"
    assert replaced.outcome == "replaced"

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
            entrypoint_ids=(source_cell_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert traversal.edges == ()


@pytest.mark.asyncio
async def test_sqlite_traversal_excludes_replaced_source_managed_target(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_traversal_excludes_replaced_source_managed_target(
        sqlite_store,
        tenant_id=f"sqlite-traversal-currentness-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_traversal_excludes_replaced_source_managed_target(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_traversal_excludes_replaced_source_managed_target(
        postgres_store,
        tenant_id=f"postgres-traversal-currentness-{uuid4().hex}",
    )

"""Behavior-preserving CellEdgeParity storage parity cases."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.search_cells import AuthorizedSearchScope

from ._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
)


class CellEdgeParityMixin:
    """CellEdges: canonical cells → immutable heads/revisions → scoped topology."""

    def _seed_cells(self, sqlite_store, run) -> tuple[str, str, str]:
        ids = tuple(str(uuid4()) for _ in range(3))
        for cell_id in ids:
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_id=cell_id,
                    cell_kind="concept",
                    content="opaque",
                    source_type="test",
                    scope_path="parity.edges",
                )
            )
        return ids

    def test_create_and_two_hop_traversal(self, sqlite_store, run):
        source, middle, target = self._seed_cells(sqlite_store, run)
        run(
            sqlite_store.create_cell_edges(
                tenant_id=TENANT,
                user_id=None,
                request=CreateCellEdgesInput(
                    tenant_id=TENANT,
                    mutations=tuple(
                        CreateCellEdgeMutation(
                            command_id=uuid4(),
                            source_cell_id=left,
                            target_cell_id=right,
                            relation=CellRelation.RELATED_TO,
                            weight=0.5,
                            evidence_refs=(),
                            review=CellEdgeReviewInput(review_state="not_required"),
                        )
                        for left, right in ((source, middle), (middle, target))
                    ),
                ),
            )
        )
        result = run(
            sqlite_store.traverse_cell_graph(
                project_id=None,
                authorized_scope=AuthorizedSearchScope(
                    tenant_id=TENANT,
                    principal_id="parity",
                    user_id=None,
                    effective_permissions=("brain:read",),
                    scope=SearchScope(mode="descendants", path="parity", max_depth=2),
                ),
                request=TraverseCellGraphInput(
                    tenant_id=TENANT,
                    entrypoint_ids=(source,),
                    relations=(CellRelation.RELATED_TO,),
                    scope=SearchScope(mode="descendants", path="parity", max_depth=2),
                    max_hops=2,
                    limit=10,
                ),
                allowed_relations=(CellRelation.RELATED_TO,),
            )
        )
        assert [edge.depth for edge in result.edges] == [1, 2]
        assert {str(node.cell_id) for node in result.nodes} == {source, middle, target}
        assert all(node.display_label is None for node in result.nodes)

    def test_cross_tenant_traversal_returns_no_topology(self, sqlite_store, run):
        source, middle, _ = self._seed_cells(sqlite_store, run)
        run(
            sqlite_store.create_cell_edges(
                tenant_id=TENANT,
                user_id=None,
                request=CreateCellEdgesInput(
                    tenant_id=TENANT,
                    mutations=(
                        CreateCellEdgeMutation(
                            command_id=uuid4(),
                            source_cell_id=source,
                            target_cell_id=middle,
                            relation=CellRelation.RELATED_TO,
                            weight=0.5,
                            evidence_refs=(),
                            review=CellEdgeReviewInput(review_state="not_required"),
                        ),
                    ),
                ),
            )
        )
        result = run(
            sqlite_store.traverse_cell_graph(
                project_id=None,
                authorized_scope=AuthorizedSearchScope(
                    tenant_id=OTHER_TENANT,
                    principal_id="other",
                    user_id=None,
                    effective_permissions=("brain:read",),
                    scope=SearchScope(mode="tenant"),
                ),
                request=TraverseCellGraphInput(
                    tenant_id=OTHER_TENANT,
                    entrypoint_ids=(source,),
                    scope=SearchScope(mode="tenant"),
                    max_hops=1,
                    limit=10,
                ),
                allowed_relations=(CellRelation.RELATED_TO,),
            )
        )
        assert result.nodes == ()
        assert result.edges == ()

    @pytest.mark.asyncio
    async def test_postgres_create_and_exact_limit_traversal(self, postgres_store):
        source, middle, target = (str(uuid4()), str(uuid4()), str(uuid4()))
        for cell_id in (source, middle, target):
            await postgres_store.upsert_cell(
                tenant_id=TENANT,
                cell_id=cell_id,
                cell_kind="concept",
                content="opaque",
                source_type="test",
                scope_path="parity.edges",
            )
        created = await postgres_store.create_cell_edges(
            tenant_id=TENANT,
            user_id=None,
            request=CreateCellEdgesInput(
                tenant_id=TENANT,
                mutations=tuple(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=left,
                        target_cell_id=right,
                        relation=CellRelation.RELATED_TO,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    )
                    for left, right in ((source, middle), (middle, target))
                ),
            ),
        )

        assert [item.status for item in created.items] == ["created", "created"]
        missing_endpoint = await postgres_store.create_cell_edges(
            tenant_id=TENANT,
            user_id=None,
            request=CreateCellEdgesInput(
                tenant_id=TENANT,
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=uuid4(),
                        target_cell_id=uuid4(),
                        relation=CellRelation.RELATED_TO,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            ),
        )
        assert missing_endpoint.items[0].fault is not None
        assert missing_endpoint.items[0].fault.code.value == "endpoint_not_visible"
        traversal = await postgres_store.traverse_cell_graph(
            project_id=None,
            authorized_scope=AuthorizedSearchScope(
                tenant_id=TENANT,
                principal_id="parity",
                user_id=None,
                effective_permissions=("brain:read",),
                scope=SearchScope(mode="descendants", path="parity", max_depth=2),
            ),
            request=TraverseCellGraphInput(
                tenant_id=TENANT,
                entrypoint_ids=(source,),
                relations=(CellRelation.RELATED_TO,),
                scope=SearchScope(mode="descendants", path="parity", max_depth=2),
                max_hops=2,
                limit=2,
            ),
            allowed_relations=(CellRelation.RELATED_TO,),
        )

        assert [edge.depth for edge in traversal.edges] == [1, 2]
        assert traversal.truncated is False

"""Behavior-preserving CellEdgeParity storage parity cases."""

from __future__ import annotations

from uuid import uuid4

from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    cell_edge_revision_content_hash,
)
from contextunity.core.search_cells import SearchScope
from services.brain.tests._storage_parity_support import OTHER_TENANT, TENANT, AsyncRunner

from contextunity.brain.cell_edges import (
    CellEdgeAuthority,
    CellEdgePolicySettings,
    CellEdgeUseCase,
)
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore

type CellEdgeStore = SqliteBrainStore | PostgresBrainStore


async def assert_public_storage_matrix(
    store: CellEdgeStore, *, traversal_limit: int, check_missing_endpoint: bool
) -> None:
    """Prove portable CellEdge storage behavior through public backend methods."""
    authority = CellEdgeAuthority(tenant_id=TENANT, principal_id="parity")
    use_case = CellEdgeUseCase(storage=store, settings=CellEdgePolicySettings(enabled=True))
    source, middle, target = (uuid4(), uuid4(), uuid4())
    for cell_id in (source, middle, target):
        await store.upsert_cell(
            tenant_id=TENANT,
            cell_id=str(cell_id),
            cell_kind="concept",
            content="opaque",
            source_type="test",
            scope_path="parity.edges",
        )
    created = await use_case.create(
        authority=authority,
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
    initial_edge = created.items[0].edge
    assert initial_edge is not None

    revised = await use_case.revise(
        authority=authority,
        request=ReviseCellEdgesInput(
            tenant_id=TENANT,
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=initial_edge.edge_id,
                    expected_revision_id=initial_edge.revision_id,
                    weight=0.75,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert revised.items[0].status == "revised"
    current_edge = revised.items[0].edge
    assert current_edge is not None

    stale = await use_case.revise(
        authority=authority,
        request=ReviseCellEdgesInput(
            tenant_id=TENANT,
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=initial_edge.edge_id,
                    expected_revision_id=initial_edge.revision_id,
                    weight=0.25,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert stale.decision == "rejected"
    stale_fault = stale.items[0].fault
    assert stale_fault is not None
    assert stale_fault.code is CellEdgeFaultCode.REVISION_CONFLICT

    scope = SearchScope(mode="descendants", path="parity", max_depth=2)
    traversal = await use_case.traverse(
        authority=authority,
        authorized_scope=AuthorizedSearchScope(
            tenant_id=TENANT,
            principal_id="parity",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=scope,
        ),
        request=TraverseCellGraphInput(
            tenant_id=TENANT,
            entrypoint_ids=(source,),
            relations=(CellRelation.RELATED_TO,),
            scope=scope,
            max_hops=2,
            limit=traversal_limit,
        ),
    )

    assert [edge.depth for edge in traversal.edges] == [1, 2]
    assert {str(node.cell_id) for node in traversal.nodes} == {
        str(source),
        str(middle),
        str(target),
    }
    assert all(node.display_label is None for node in traversal.nodes)
    current_traversal_edge = next(
        edge for edge in traversal.edges if edge.edge_id == initial_edge.edge_id
    )
    assert (
        current_traversal_edge.revision_id,
        current_traversal_edge.source_cell_id,
        current_traversal_edge.target_cell_id,
        current_traversal_edge.relation,
        current_traversal_edge.weight,
        current_traversal_edge.evidence_refs,
        current_traversal_edge.review,
        current_traversal_edge.origin,
    ) == (
        current_edge.revision_id,
        current_edge.source_cell_id,
        current_edge.target_cell_id,
        current_edge.relation,
        current_edge.weight,
        current_edge.evidence_refs,
        current_edge.review,
        current_edge.origin,
    )
    assert current_traversal_edge.content_hash == cell_edge_revision_content_hash(
        CellEdgeRevisionContent(
            source_cell_id=current_traversal_edge.source_cell_id,
            target_cell_id=current_traversal_edge.target_cell_id,
            relation=current_traversal_edge.relation,
            weight=current_traversal_edge.weight,
            evidence_refs=current_traversal_edge.evidence_refs,
            review=current_traversal_edge.review,
            origin=current_traversal_edge.origin,
        )
    )
    assert current_traversal_edge.weight == 0.75
    assert current_traversal_edge.weight != 0.25
    assert traversal.truncated is False

    other_tenant = await use_case.traverse(
        authority=CellEdgeAuthority(tenant_id=OTHER_TENANT, principal_id="other"),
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
    )
    assert other_tenant.nodes == ()
    assert other_tenant.edges == ()

    if check_missing_endpoint:
        missing_endpoint = await use_case.create(
            authority=authority,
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
        missing_fault = missing_endpoint.items[0].fault
        assert missing_fault is not None
        assert missing_fault.code is CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE


class CellEdgeParityMixin:
    """CellEdges: canonical cells → immutable heads/revisions → scoped topology."""

    def test_create_and_two_hop_traversal(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        run(
            assert_public_storage_matrix(
                sqlite_store, traversal_limit=10, check_missing_endpoint=False
            )
        )

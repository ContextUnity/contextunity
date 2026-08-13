"""Brain-owned CellEdge lifecycle policy implementation."""

from __future__ import annotations

from typing import TypeGuard

from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeEvidenceRef,
    CellEdgeFaultCode,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)

from contextunity.brain._cell_edge_batch_decisions import (
    create_duplicate_faults,
    reject_batch,
    reject_batch_faults,
    revise_duplicate_faults,
)
from contextunity.brain._cell_edge_contracts import (
    CellEdgeAuthority,
    CellEdgePolicySettings,
    CellEdgeStoragePort,
    DocumentGraphCellEdgeAuthority,
)
from contextunity.brain.core.exceptions import BrainStorageError, CellEdgeUnavailableError
from contextunity.brain.search_cells import AuthorizedSearchScope


class CellEdgeUseCase:
    """One policy owner shared by public handlers and private ingestion."""

    def __init__(self, *, storage: CellEdgeStoragePort, settings: CellEdgePolicySettings) -> None:
        self._storage = storage
        self._settings = settings

    def _validate_relations(self, relations: tuple[CellRelation, ...]) -> frozenset[int]:
        allowed = frozenset(self._settings.allowed_relations)
        return frozenset(
            index for index, relation in enumerate(relations) if relation not in allowed
        )

    @staticmethod
    def _owner_refs(
        evidence_refs: tuple[CellEdgeEvidenceRef, ...],
        review_ref: CellEdgeEvidenceRef | None,
    ) -> tuple[CellEdgeEvidenceRef, ...]:
        """Validate stored evidence and reviewed provenance through the same owner gate."""
        return evidence_refs if review_ref is None else (*evidence_refs, review_ref)

    async def validate_create(
        self,
        *,
        authority: CellEdgeAuthority,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult | None:
        """Run the public create-command gate before canonical storage mutation."""
        if authority.tenant_id != request.tenant_id:
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.PERMISSION_DENIED
            )
        if not self._settings.enabled:
            return reject_batch(count=len(request.mutations), code=CellEdgeFaultCode.UNAVAILABLE)
        if len(request.mutations) > self._settings.max_batch_size:
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.BUDGET_EXCEEDED
            )
        duplicate_faults = create_duplicate_faults(request)
        if duplicate_faults:
            return reject_batch_faults(count=len(request.mutations), faults=duplicate_faults)
        relation_failures = self._validate_relations(
            tuple(mutation.relation for mutation in request.mutations)
        )
        if relation_failures:
            return reject_batch(
                count=len(request.mutations),
                code=CellEdgeFaultCode.INVALID_RELATION,
                offending_indices=relation_failures,
            )
        endpoint_pairs = tuple(
            (mutation.source_cell_id, mutation.target_cell_id) for mutation in request.mutations
        )
        try:
            visible_endpoints = await self._storage.validate_cell_edge_endpoints(
                tenant_id=authority.tenant_id,
                user_id=authority.user_id,
                endpoint_pairs=endpoint_pairs,
            )
        except BrainStorageError:
            return reject_batch(
                count=len(request.mutations),
                code=CellEdgeFaultCode.BACKEND_UNAVAILABLE,
            )
        if len(visible_endpoints) != len(request.mutations):
            return reject_batch(
                count=len(request.mutations),
                code=CellEdgeFaultCode.BACKEND_UNAVAILABLE,
            )
        endpoint_faults = {
            index: CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
            for index, visible in enumerate(visible_endpoints)
            if not visible
        }
        if endpoint_faults:
            return reject_batch_faults(
                count=len(request.mutations),
                faults=endpoint_faults,
            )
        evidence_faults: dict[int, CellEdgeFaultCode] = {}
        for index, mutation in enumerate(request.mutations):
            owner_refs = self._owner_refs(mutation.evidence_refs, mutation.review.review_ref)
            if len(owner_refs) > self._settings.max_evidence_refs:
                evidence_faults[index] = CellEdgeFaultCode.BUDGET_EXCEEDED
                continue
            if not owner_refs:
                continue
            try:
                valid = await self._storage.validate_cell_edge_evidence(
                    tenant_id=authority.tenant_id,
                    user_id=authority.user_id,
                    project_id=authority.project_id,
                    refs=owner_refs,
                )
            except BrainStorageError:
                evidence_faults[index] = CellEdgeFaultCode.BACKEND_UNAVAILABLE
                continue
            if not valid:
                evidence_faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
        if evidence_faults:
            return reject_batch_faults(count=len(request.mutations), faults=evidence_faults)
        return None

    async def create(
        self,
        *,
        authority: CellEdgeAuthority,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult:
        if rejection := await self.validate_create(authority=authority, request=request):
            return rejection
        return await self._storage.create_cell_edges(
            tenant_id=authority.tenant_id,
            user_id=authority.user_id,
            project_id=authority.project_id,
            request=request,
        )

    async def create_in_transaction_for_document_graph(
        self,
        *,
        transaction: object,
        authority: object,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult:
        """Apply a closed derived-graph create against one caller-owned transaction."""
        if not _is_document_graph_authority(authority) or (
            authority.tenant_id != request.tenant_id
            or authority.principal_id
            != f"document-graph-source-owner:{authority.source_id}:{authority.source_revision_id}"
            or authority.project_id is not None
            or authority.cell_visibility
            != ("private" if authority.source_visibility == "user" else "tenant")
        ):
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.PERMISSION_DENIED
            )
        if len(request.mutations) > 1_024:
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.PERMISSION_DENIED
            )
        duplicate_faults = create_duplicate_faults(request)
        if duplicate_faults:
            return reject_batch_faults(count=len(request.mutations), faults=duplicate_faults)
        relation_failures = frozenset(
            index
            for index, mutation in enumerate(request.mutations)
            if mutation.relation is not CellRelation.RELATED_TO
            or len(self._owner_refs(mutation.evidence_refs, mutation.review.review_ref)) != 1
        )
        if relation_failures:
            return reject_batch(
                count=len(request.mutations),
                code=CellEdgeFaultCode.INVALID_RELATION,
                offending_indices=relation_failures,
            )
        return await self._storage.create_cell_edges_in_transaction_for_document_graph(
            transaction=transaction,
            authority=authority,
            request=request,
        )

    async def revise(
        self,
        *,
        authority: CellEdgeAuthority,
        request: ReviseCellEdgesInput,
    ) -> CellEdgeBatchResult:
        if authority.tenant_id != request.tenant_id:
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.PERMISSION_DENIED
            )
        if not self._settings.enabled:
            return reject_batch(count=len(request.mutations), code=CellEdgeFaultCode.UNAVAILABLE)
        if len(request.mutations) > self._settings.max_batch_size:
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.BUDGET_EXCEEDED
            )
        duplicate_faults = revise_duplicate_faults(request)
        if duplicate_faults:
            return reject_batch_faults(count=len(request.mutations), faults=duplicate_faults)
        try:
            visible_targets = await self._storage.validate_cell_edge_revision_targets(
                tenant_id=authority.tenant_id,
                user_id=authority.user_id,
                edge_ids=tuple(mutation.edge_id for mutation in request.mutations),
            )
        except BrainStorageError:
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.BACKEND_UNAVAILABLE
            )
        if len(visible_targets) != len(request.mutations):
            return reject_batch(
                count=len(request.mutations), code=CellEdgeFaultCode.BACKEND_UNAVAILABLE
            )
        invisible_targets = {
            index: CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
            for index, visible in enumerate(visible_targets)
            if not visible
        }
        if invisible_targets:
            return reject_batch_faults(count=len(request.mutations), faults=invisible_targets)
        evidence_faults: dict[int, CellEdgeFaultCode] = {}
        for index, mutation in enumerate(request.mutations):
            owner_refs = self._owner_refs(mutation.evidence_refs, mutation.review.review_ref)
            if len(owner_refs) > self._settings.max_evidence_refs:
                evidence_faults[index] = CellEdgeFaultCode.BUDGET_EXCEEDED
                continue
            if not owner_refs:
                continue
            try:
                valid = await self._storage.validate_cell_edge_evidence(
                    tenant_id=authority.tenant_id,
                    user_id=authority.user_id,
                    project_id=authority.project_id,
                    refs=owner_refs,
                )
            except BrainStorageError:
                evidence_faults[index] = CellEdgeFaultCode.BACKEND_UNAVAILABLE
                continue
            if not valid:
                evidence_faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
        if evidence_faults:
            return reject_batch_faults(count=len(request.mutations), faults=evidence_faults)
        return await self._storage.revise_cell_edges(
            tenant_id=authority.tenant_id,
            user_id=authority.user_id,
            project_id=authority.project_id,
            request=request,
            allowed_relations=self._settings.allowed_relations,
        )

    async def traverse(
        self,
        *,
        authority: CellEdgeAuthority,
        authorized_scope: AuthorizedSearchScope,
        request: TraverseCellGraphInput,
    ) -> CellGraphTraversal:
        if (
            authority.tenant_id != request.tenant_id
            or authorized_scope.tenant_id != authority.tenant_id
            or authorized_scope.principal_id != authority.principal_id
            or authorized_scope.user_id != authority.user_id
        ):
            raise CellEdgeUnavailableError("tenant selector is not authorized")
        if not self._settings.enabled:
            raise CellEdgeUnavailableError("cell_edges are disabled")
        if (
            len(request.entrypoint_ids) > self._settings.max_entrypoints
            or request.max_hops > self._settings.max_hops
            or request.limit > self._settings.max_results
        ):
            raise CellEdgeUnavailableError("CellEdge traversal exceeds configured budget")
        requested_relations = request.relations or self._settings.allowed_relations
        relation_failures = self._validate_relations(requested_relations)
        if relation_failures:
            raise CellEdgeUnavailableError("CellEdge traversal relation is not allowed")
        return await self._storage.traverse_cell_graph(
            authorized_scope=authorized_scope,
            project_id=authority.project_id,
            request=request,
            allowed_relations=requested_relations,
        )


def _is_document_graph_authority(
    authority: object,
) -> TypeGuard[DocumentGraphCellEdgeAuthority]:
    """Accept only the resolver-minted private snapshot authority."""
    return isinstance(authority, DocumentGraphCellEdgeAuthority)

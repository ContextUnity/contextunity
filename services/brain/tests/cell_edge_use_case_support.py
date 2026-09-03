"""Typed CellEdge use-case storage boundary support."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeEvidenceRef,
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)

from contextunity.brain._cell_edge_contracts import (
    CellEdgeStoragePort,
    PreparedDocumentGraphCellEdgeCommand,
)
from contextunity.brain.graph_enrichment._models import DerivedDocumentGraphCellReceipt
from contextunity.brain.search_cells import AuthorizedSearchScope


@dataclass(frozen=True)
class EvidenceValidationCall:
    tenant_id: str
    user_id: str | None
    project_id: str | None
    refs: tuple[CellEdgeEvidenceRef, ...]


class CellEdgeUseCaseStorageStub(CellEdgeStoragePort):
    def __init__(
        self,
        *,
        evidence_valid: bool = True,
        evidence_results: tuple[bool, ...] = (),
        endpoints_visible: tuple[bool, ...] = (),
        revision_targets_visible: tuple[bool, ...] = (),
    ) -> None:
        self.evidence_valid = evidence_valid
        self.evidence_results = list(evidence_results)
        self.endpoints_visible = endpoints_visible
        self.revision_targets_visible = revision_targets_visible
        self.create_calls = 0
        self.evidence_calls: list[EvidenceValidationCall] = []
        self.revision_target_calls = 0

    async def validate_cell_edge_evidence(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
    ) -> bool:
        self.evidence_calls.append(
            EvidenceValidationCall(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                refs=refs,
            )
        )
        if self.evidence_results:
            return self.evidence_results.pop(0)
        return self.evidence_valid

    async def validate_cell_edge_endpoints(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        endpoint_pairs: tuple[tuple[UUID, UUID], ...],
    ) -> tuple[bool, ...]:
        return self.endpoints_visible or tuple(True for _ in endpoint_pairs)

    async def create_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult:
        self.create_calls += 1
        raise AssertionError("storage must not be called by this policy rejection")

    async def validate_cell_edge_revision_targets(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        edge_ids: tuple[UUID, ...],
    ) -> tuple[bool, ...]:
        self.revision_target_calls += 1
        return self.revision_targets_visible or tuple(True for _ in edge_ids)

    async def revise_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: ReviseCellEdgesInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellEdgeBatchResult:
        raise AssertionError("storage must not be called by this policy rejection")

    async def traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal:
        raise AssertionError("storage must not be called by this policy rejection")

    async def create_prepared_document_graph_cell_edges_in_transaction(
        self,
        *,
        transaction: object,
        prepared: PreparedDocumentGraphCellEdgeCommand,
        receipt: DerivedDocumentGraphCellReceipt,
    ) -> CellEdgeBatchResult:
        raise AssertionError("storage must not be called by this policy rejection")


def create_request() -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=uuid4(),
                target_cell_id=uuid4(),
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                evidence_refs=(),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )


def fault_codes(result: CellEdgeBatchResult) -> tuple[CellEdgeFaultCode, ...]:
    faults = tuple(item.fault for item in result.items)
    assert all(fault is not None for fault in faults)
    return tuple(fault.code for fault in faults if fault is not None)

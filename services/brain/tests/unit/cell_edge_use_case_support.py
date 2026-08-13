"""Shared CellEdge use-case test doubles and request builders."""

from uuid import uuid4

from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
)


class _Storage:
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
        self.transaction_create_calls = 0
        self.evidence_calls: list[dict[str, object]] = []
        self.revision_target_calls = 0

    async def validate_cell_edge_evidence(self, **kwargs: object) -> bool:
        self.evidence_calls.append(kwargs)
        if self.evidence_results:
            return self.evidence_results.pop(0)
        return self.evidence_valid

    async def validate_cell_edge_endpoints(
        self,
        *,
        endpoint_pairs: tuple[tuple[object, object], ...],
        **_kwargs: object,
    ) -> tuple[bool, ...]:
        return self.endpoints_visible or tuple(True for _ in endpoint_pairs)

    async def create_cell_edges(self, **_kwargs: object) -> CellEdgeBatchResult:
        self.create_calls += 1
        raise AssertionError("storage must not be called by this policy rejection")

    async def create_cell_edges_in_transaction_for_document_graph(
        self, **_kwargs: object
    ) -> CellEdgeBatchResult:
        self.transaction_create_calls += 1
        raise AssertionError("storage must not be called by this policy rejection")

    async def validate_cell_edge_revision_targets(
        self,
        *,
        edge_ids: tuple[object, ...],
        **_kwargs: object,
    ) -> tuple[bool, ...]:
        self.revision_target_calls += 1
        return self.revision_targets_visible or tuple(True for _ in edge_ids)

    async def revise_cell_edges(self, **_kwargs: object) -> CellEdgeBatchResult:
        raise AssertionError("storage must not be called by this policy rejection")

    async def traverse_cell_graph(self, **_kwargs: object) -> CellGraphTraversal:
        raise AssertionError("storage must not be called by this policy rejection")


def _request() -> CreateCellEdgesInput:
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


def _fault_codes(result: CellEdgeBatchResult) -> tuple[CellEdgeFaultCode, ...]:
    faults = tuple(item.fault for item in result.items)
    assert all(fault is not None for fault in faults)
    return tuple(fault.code for fault in faults if fault is not None)

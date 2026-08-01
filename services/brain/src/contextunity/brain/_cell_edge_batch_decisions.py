"""Atomic CellEdge batch rejection and duplicate-decision helpers."""

from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeFault,
    CellEdgeFaultCode,
    CellRelation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    cell_edge_command_digest,
)


def reject_batch(
    *,
    count: int,
    code: CellEdgeFaultCode,
    offending_indices: frozenset[int] | None = None,
) -> CellEdgeBatchResult:
    """Build an all-or-nothing external fault without leaking sibling state."""
    offenders = offending_indices or frozenset(range(count))
    items = tuple(
        CellEdgeBatchItem(
            input_index=index,
            status="rejected",
            fault=CellEdgeFault(
                code=code if index in offenders else CellEdgeFaultCode.BATCH_ABORTED
            ),
        )
        for index in range(count)
    )
    return CellEdgeBatchResult(decision="rejected", items=items)


def reject_batch_faults(*, count: int, faults: dict[int, CellEdgeFaultCode]) -> CellEdgeBatchResult:
    """Preserve every independently established item fault in an atomic rejection."""
    return CellEdgeBatchResult(
        decision="rejected",
        items=tuple(
            CellEdgeBatchItem(
                input_index=index,
                status="rejected",
                fault=CellEdgeFault(code=faults.get(index, CellEdgeFaultCode.BATCH_ABORTED)),
            )
            for index in range(count)
        ),
    )


def create_duplicate_faults(request: CreateCellEdgesInput) -> dict[int, CellEdgeFaultCode]:
    identity_indices: dict[tuple[UUID, UUID, CellRelation], list[int]] = {}
    command_indices: dict[UUID, list[int]] = {}
    for index, mutation in enumerate(request.mutations):
        identity = (mutation.source_cell_id, mutation.target_cell_id, mutation.relation)
        identity_indices.setdefault(identity, []).append(index)
        command_indices.setdefault(mutation.command_id, []).append(index)

    faults: dict[int, CellEdgeFaultCode] = {}
    for indices in identity_indices.values():
        if len(indices) > 1:
            faults.update(dict.fromkeys(indices, CellEdgeFaultCode.DUPLICATE_MUTATION))
    for indices in command_indices.values():
        if len(indices) > 1:
            digests = {cell_edge_command_digest(request.mutations[index]) for index in indices}
            code = (
                CellEdgeFaultCode.IDEMPOTENCY_CONFLICT
                if len(digests) > 1
                else CellEdgeFaultCode.DUPLICATE_MUTATION
            )
            faults.update(dict.fromkeys(indices, code))
    return faults


def revise_duplicate_faults(request: ReviseCellEdgesInput) -> dict[int, CellEdgeFaultCode]:
    edge_indices: dict[UUID, list[int]] = {}
    command_indices: dict[UUID, list[int]] = {}
    for index, mutation in enumerate(request.mutations):
        edge_indices.setdefault(mutation.edge_id, []).append(index)
        command_indices.setdefault(mutation.command_id, []).append(index)

    faults: dict[int, CellEdgeFaultCode] = {}
    for indices in edge_indices.values():
        if len(indices) > 1:
            faults.update(dict.fromkeys(indices, CellEdgeFaultCode.DUPLICATE_MUTATION))
    for indices in command_indices.values():
        if len(indices) > 1:
            digests = {cell_edge_command_digest(request.mutations[index]) for index in indices}
            code = (
                CellEdgeFaultCode.IDEMPOTENCY_CONFLICT
                if len(digests) > 1
                else CellEdgeFaultCode.DUPLICATE_MUTATION
            )
            faults.update(dict.fromkeys(indices, code))
    return faults

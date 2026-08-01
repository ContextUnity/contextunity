"""Shared closed result construction for SQLite CellEdge mutations."""

from __future__ import annotations

import sqlite3
from typing import Literal

from contextunity.core.cell_edges import (
    CELL_EDGE_FORMAT_VERSION,
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeEvidenceRef,
    CellEdgeProjection,
    CreateCellEdgeMutation,
    ReviseCellEdgeMutation,
    cell_edge_command_bytes,
    cell_edge_command_digest,
)

from ._cell_edges_common import encode_json


def cell_edge_owner_refs(
    evidence_refs: tuple[CellEdgeEvidenceRef, ...],
    review_ref: CellEdgeEvidenceRef | None,
) -> tuple[CellEdgeEvidenceRef, ...]:
    """Return the complete evidence-owner set for one immutable revision."""
    return evidence_refs if review_ref is None else (*evidence_refs, review_ref)


def applied_mutation_result(
    *,
    count: int,
    changed_indices: set[int],
    projections: dict[int, CellEdgeProjection],
    changed_status: Literal["created", "revised"],
) -> CellEdgeBatchResult:
    """Build one ordered successful batch without duplicating projection logic."""
    return CellEdgeBatchResult(
        decision="applied",
        items=tuple(
            CellEdgeBatchItem(
                input_index=index,
                status=changed_status if index in changed_indices else "no_change",
                edge=projections[index],
            )
            for index in range(count)
        ),
    )


def record_applied_command(
    db: sqlite3.Connection,
    *,
    tenant_id: str,
    mutation: CreateCellEdgeMutation | ReviseCellEdgeMutation,
    projection: CellEdgeProjection,
) -> None:
    """Persist the canonical command ledger row bound to its exact projection."""
    db.execute(
        "INSERT INTO cell_edge_commands "
        "(tenant_id, command_id, semantic_digest, format_version, "
        "canonical_payload_bytes, decision, result_payload) "
        "VALUES (?, ?, ?, ?, ?, 'applied', ?)",
        (
            tenant_id,
            str(mutation.command_id),
            cell_edge_command_digest(mutation),
            CELL_EDGE_FORMAT_VERSION,
            cell_edge_command_bytes(mutation),
            encode_json(projection.model_dump(mode="json")),
        ),
    )


__all__ = [
    "applied_mutation_result",
    "cell_edge_owner_refs",
    "record_applied_command",
]

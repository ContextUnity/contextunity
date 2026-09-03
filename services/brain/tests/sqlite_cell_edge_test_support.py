"""SQLite CellEdge multiprocessing test support."""

from __future__ import annotations

import asyncio
from multiprocessing.connection import Connection
from multiprocessing.synchronize import Event
from uuid import UUID, uuid4

from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
)

from contextunity.brain.storage.sqlite.store import SqliteBrainStore


def run_concurrent_revise_worker(
    db_path: str,
    *,
    edge_id: UUID,
    revision_id: UUID,
    weight: float,
    ready: Event,
    release: Event,
    result_connection: Connection,
) -> None:
    store = SqliteBrainStore(db_path=db_path, vector_dim=8)
    try:
        ready.set()
        if not release.wait(timeout=2):
            return
        result = asyncio.run(
            store.revise_cell_edges(
                tenant_id="tenant-a",
                user_id=None,
                allowed_relations=(CellRelation.SUPPORTS,),
                request=ReviseCellEdgesInput(
                    tenant_id="tenant-a",
                    mutations=(
                        ReviseCellEdgeMutation(
                            command_id=uuid4(),
                            edge_id=edge_id,
                            expected_revision_id=revision_id,
                            weight=weight,
                            evidence_refs=(),
                            review=CellEdgeReviewInput(review_state="not_required"),
                        ),
                    ),
                ),
            )
        )
        result_connection.send(result)
    finally:
        result_connection.close()

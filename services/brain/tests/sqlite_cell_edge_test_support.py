"""SQLite CellEdge multiprocessing test support."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.synchronize import Event
from uuid import UUID, uuid4

from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
)


@dataclass(frozen=True)
class ConcurrentReviseWorkerFailure:
    """Diagnostic delivered when the spawned revise worker cannot proceed."""

    phase: str
    detail: str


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
    try:
        ready.set()
        try:
            from contextunity.brain.storage.sqlite.store import SqliteBrainStore

            store = SqliteBrainStore(db_path=db_path, vector_dim=8)
        except Exception as error:
            result_connection.send(
                ConcurrentReviseWorkerFailure("startup", f"{type(error).__name__}: {error}")
            )
            return
        if not release.wait(timeout=2):
            result_connection.send(
                ConcurrentReviseWorkerFailure("release", "parent did not release worker")
            )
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
    except Exception as error:
        result_connection.send(
            ConcurrentReviseWorkerFailure("execution", f"{type(error).__name__}: {error}")
        )
    finally:
        result_connection.close()

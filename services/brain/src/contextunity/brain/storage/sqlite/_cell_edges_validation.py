"""SQLite CellEdge evidence and endpoint validation."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeEvidenceRef,
    CellGraphEdge,
    CellGraphNode,
    UuidCellEdgeEvidenceRef,
)
from pydantic import TypeAdapter

from contextunity.brain.core.exceptions import (
    BrainStorageError,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ._cell_edges_common import (
    cell_visible,
)
from ._cell_edges_projection import SqliteCellEdgeProjectionLayer

_CELL_GRAPH_EDGE_BATCH = TypeAdapter(tuple[CellGraphEdge, ...])
_CELL_GRAPH_NODE_BATCH = TypeAdapter(tuple[CellGraphNode, ...])


def cell_edge_evidence_visible(
    db: sqlite3.Connection,
    *,
    tenant_id: str,
    user_id: str | None,
    project_id: str | None,
    refs: tuple[CellEdgeEvidenceRef, ...],
) -> bool:
    """Resolve evidence through the transaction-owned validation implementation."""
    return SqliteCellEdgeValidationLayer.resolve_cell_edge_evidence(
        db,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        refs=refs,
    )


class SqliteCellEdgeValidationLayer(SqliteCellEdgeProjectionLayer):
    """Persist immutable revisions; never use conflict-update merge semantics."""

    @staticmethod
    def resolve_cell_edge_evidence(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
    ) -> bool:
        """Resolve closed refs using an existing tenant-local transaction."""
        for ref in refs:
            if isinstance(ref, UuidCellEdgeEvidenceRef):
                identifier = str(ref.id)
                if ref.kind == "brain_cell":
                    row = db.execute(
                        "SELECT user_id, visibility FROM cells WHERE tenant_id = ? AND id = ? "
                        f"AND {CELL_CURRENTNESS_SQL}",
                        (tenant_id, identifier),
                    ).fetchone()
                    if row is None or not cell_visible(row, user_id):
                        return False
                elif ref.kind == "brain_synapse":
                    if (
                        db.execute(
                            "SELECT 1 FROM synapses WHERE tenant_id = ? AND id = ?",
                            (tenant_id, identifier),
                        ).fetchone()
                        is None
                    ):
                        return False
                elif ref.kind in {"execution_trace", "final_verdict"}:
                    row = db.execute(
                        "SELECT user_id, final_verdict FROM execution_traces "
                        "WHERE tenant_id = ? AND id = ?",
                        (tenant_id, identifier),
                    ).fetchone()
                    if row is None or (row["user_id"] is not None and row["user_id"] != user_id):
                        return False
                    if ref.kind == "final_verdict" and (
                        row["final_verdict"] is None or row["final_verdict"] == "{}"
                    ):
                        return False
                elif ref.kind == "debug_case":
                    if (
                        db.execute(
                            "SELECT 1 FROM debug_cases WHERE tenant_id = ? AND case_id = ?",
                            (tenant_id, identifier),
                        ).fetchone()
                        is None
                    ):
                        return False
                else:
                    return False
                continue
            identity = ref.artifact_ref.identity
            if (
                project_id is None
                or identity.tenant_id != tenant_id
                or identity.project_id != project_id
            ):
                return False
            row = db.execute(
                "SELECT trace_id, graph_run_id, invocation_id, provider_attempt_id, artifact_kind, "
                "capture_state, storage_state, content_digest, request_bytes, response_bytes "
                "FROM execution_trace_artifacts "
                "WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?",
                (tenant_id, project_id, str(ref.artifact_ref.artifact_id)),
            ).fetchone()
            if row is None or any(
                (
                    str(row["trace_id"]) != str(identity.trace_id),
                    str(row["graph_run_id"]) != str(identity.graph_run_id),
                    str(row["invocation_id"]) != str(identity.invocation_id),
                    str(row["provider_attempt_id"]) != str(identity.provider_attempt_id),
                    row["artifact_kind"] != identity.artifact_kind,
                    row["capture_state"] != ref.artifact_ref.capture_state,
                    row["storage_state"] != ref.artifact_ref.storage_state,
                    row["content_digest"] != ref.artifact_ref.content_digest,
                    row["request_bytes"] != ref.artifact_ref.request_bytes,
                    row["response_bytes"] != ref.artifact_ref.response_bytes,
                )
            ):
                return False
        return True

    async def _validate_cell_edge_evidence(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
    ) -> bool:
        """Resolve closed refs in their tenant-local owner without an existence oracle."""
        with self._get_connection() as db:
            return self.resolve_cell_edge_evidence(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                refs=refs,
            )

    async def validate_cell_edge_evidence(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
    ) -> bool:
        if not refs:
            return True
        try:
            return await self._validate_cell_edge_evidence(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                refs=refs,
            )
        except sqlite3.Error as exc:
            raise BrainStorageError("CellEdge evidence backend is unavailable") from exc

    async def validate_cell_edge_endpoints(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        endpoint_pairs: tuple[tuple[UUID, UUID], ...],
    ) -> tuple[bool, ...]:
        """Preflight endpoint visibility before any evidence-owner lookup."""
        try:
            with self._get_connection() as db:
                return tuple(
                    self._endpoint_is_visible(
                        db,
                        tenant_id=tenant_id,
                        cell_id=str(source_cell_id),
                        user_id=user_id,
                    )
                    and self._endpoint_is_visible(
                        db,
                        tenant_id=tenant_id,
                        cell_id=str(target_cell_id),
                        user_id=user_id,
                    )
                    for source_cell_id, target_cell_id in endpoint_pairs
                )
        except sqlite3.Error as exc:
            raise BrainStorageError("CellEdge endpoint backend is unavailable") from exc

    async def validate_cell_edge_revision_targets(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        edge_ids: tuple[UUID, ...],
    ) -> tuple[bool, ...]:
        """Preflight edge and current endpoint visibility before evidence lookup."""
        try:
            with self._get_connection() as db:
                results: list[bool] = []
                for edge_id in edge_ids:
                    current = self._load_current_edge(db, tenant_id=tenant_id, edge_id=str(edge_id))
                    results.append(
                        current is not None
                        and self._endpoint_is_visible(
                            db,
                            tenant_id=tenant_id,
                            cell_id=str(current["source_cell_id"]),
                            user_id=user_id,
                        )
                        and self._endpoint_is_visible(
                            db,
                            tenant_id=tenant_id,
                            cell_id=str(current["target_cell_id"]),
                            user_id=user_id,
                        )
                    )
                return tuple(results)
        except sqlite3.Error as exc:
            raise BrainStorageError("CellEdge revision target backend is unavailable") from exc

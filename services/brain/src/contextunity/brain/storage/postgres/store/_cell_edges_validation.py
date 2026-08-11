"""PostgreSQL CellEdge evidence and endpoint validation."""

from __future__ import annotations

from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeEvidenceRef,
    UuidCellEdgeEvidenceRef,
)
from psycopg import Error as PsycopgError

from contextunity.brain.core.exceptions import (
    BrainStorageError,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ._cell_edges_common import (
    lock_source_cell_lifecycle,
    visible,
)
from ._cell_edges_projection import PostgresCellEdgeProjectionLayer
from .helpers import PgConnection, fetch_all


async def cell_edge_evidence_visible(
    conn: PgConnection,
    *,
    tenant_id: str,
    user_id: str | None,
    project_id: str | None,
    refs: tuple[CellEdgeEvidenceRef, ...],
    lock: bool = False,
) -> bool:
    """Resolve evidence through the transaction-owned validation implementation."""
    return await PostgresCellEdgeValidationLayer.resolve_cell_edge_evidence(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        refs=refs,
        lock=lock,
    )


class PostgresCellEdgeValidationLayer(PostgresCellEdgeProjectionLayer):
    """Persist logical heads and immutable revisions without merge or upsert semantics."""

    @staticmethod
    async def resolve_cell_edge_evidence(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
        lock: bool = False,
    ) -> bool:
        """Resolve closed refs in their tenant-local owner without an existence oracle."""
        lock_clause = " FOR SHARE" if lock else ""
        for ref in refs:
            if isinstance(ref, UuidCellEdgeEvidenceRef):
                identifier = str(ref.id)
                if ref.kind == "brain_cell":
                    rows = await fetch_all(
                        conn,
                        "SELECT user_id, visibility, source_id, source_revision_id::text AS source_revision_id "
                        "FROM cells "
                        "WHERE tenant_id = %(tenant_id)s AND id = %(id)s AND "
                        + CELL_CURRENTNESS_SQL
                        + lock_clause,
                        {"tenant_id": tenant_id, "id": identifier},
                    )
                    if not rows or not visible(rows[0], user_id):
                        return False
                    if lock and not await lock_source_cell_lifecycle(
                        conn,
                        tenant_id=tenant_id,
                        source_id=rows[0].get("source_id"),
                        source_revision_id=rows[0].get("source_revision_id"),
                    ):
                        return False
                    if lock:
                        rows = await fetch_all(
                            conn,
                            "SELECT user_id, visibility FROM cells "
                            "WHERE tenant_id = %(tenant_id)s AND id = %(id)s AND "
                            + CELL_CURRENTNESS_SQL
                            + lock_clause,
                            {"tenant_id": tenant_id, "id": identifier},
                        )
                        if not rows or not visible(rows[0], user_id):
                            return False
                elif ref.kind == "brain_synapse":
                    rows = await fetch_all(
                        conn,
                        "SELECT 1 FROM synapses WHERE tenant_id = %(tenant_id)s AND id = %(id)s"
                        + lock_clause,
                        {"tenant_id": tenant_id, "id": identifier},
                    )
                    if not rows:
                        return False
                elif ref.kind in {"execution_trace", "final_verdict"}:
                    rows = await fetch_all(
                        conn,
                        "SELECT user_id, final_verdict FROM execution_traces "
                        "WHERE tenant_id = %(tenant_id)s AND id = %(id)s" + lock_clause,
                        {"tenant_id": tenant_id, "id": identifier},
                    )
                    if not rows or (
                        rows[0].get("user_id") is not None and rows[0].get("user_id") != user_id
                    ):
                        return False
                    if ref.kind == "final_verdict" and (
                        rows[0].get("final_verdict") is None or rows[0].get("final_verdict") == {}
                    ):
                        return False
                elif ref.kind == "debug_case":
                    rows = await fetch_all(
                        conn,
                        "SELECT 1 FROM debug_cases "
                        "WHERE tenant_id = %(tenant_id)s AND case_id = %(id)s" + lock_clause,
                        {"tenant_id": tenant_id, "id": identifier},
                    )
                    if not rows:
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
            rows = await fetch_all(
                conn,
                "SELECT trace_id, graph_run_id, invocation_id, provider_attempt_id, artifact_kind, "
                "capture_state, storage_state, content_digest, request_bytes, response_bytes "
                "FROM execution_trace_artifacts WHERE tenant_id = %(tenant_id)s "
                "AND project_id = %(project_id)s AND artifact_id = %(artifact_id)s" + lock_clause,
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": str(ref.artifact_ref.artifact_id),
                },
            )
            if not rows:
                return False
            row = rows[0]
            if any(
                (
                    str(row.get("trace_id")) != str(identity.trace_id),
                    str(row.get("graph_run_id")) != str(identity.graph_run_id),
                    str(row.get("invocation_id")) != str(identity.invocation_id),
                    str(row.get("provider_attempt_id")) != str(identity.provider_attempt_id),
                    row.get("artifact_kind") != identity.artifact_kind,
                    row.get("capture_state") != ref.artifact_ref.capture_state,
                    row.get("storage_state") != ref.artifact_ref.storage_state,
                    row.get("content_digest") != ref.artifact_ref.content_digest,
                    row.get("request_bytes") != ref.artifact_ref.request_bytes,
                    row.get("response_bytes") != ref.artifact_ref.response_bytes,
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
        async with await self.tenant_connection(tenant_id) as conn:
            return await self.resolve_cell_edge_evidence(
                conn,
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
        except PsycopgError as exc:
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
            async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
                results: list[bool] = []
                for source_cell_id, target_cell_id in endpoint_pairs:
                    source_visible = await self._cell_visible(
                        conn,
                        tenant_id=tenant_id,
                        cell_id=str(source_cell_id),
                        user_id=user_id,
                    )
                    target_visible = source_visible and await self._cell_visible(
                        conn,
                        tenant_id=tenant_id,
                        cell_id=str(target_cell_id),
                        user_id=user_id,
                    )
                    results.append(source_visible and target_visible)
                return tuple(results)
        except PsycopgError as exc:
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
            async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
                results: list[bool] = []
                for edge_id in edge_ids:
                    current = await self._current(conn, tenant_id=tenant_id, edge_id=str(edge_id))
                    results.append(
                        current is not None
                        and await self._cell_visible(
                            conn,
                            tenant_id=tenant_id,
                            cell_id=str(current["source_cell_id"]),
                            user_id=user_id,
                        )
                        and await self._cell_visible(
                            conn,
                            tenant_id=tenant_id,
                            cell_id=str(current["target_cell_id"]),
                            user_id=user_id,
                        )
                    )
                return tuple(results)
        except PsycopgError as exc:
            raise BrainStorageError("CellEdge revision target backend is unavailable") from exc

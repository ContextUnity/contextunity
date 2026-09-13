"""PostgreSQL CellEdge projection and visibility loading."""

from __future__ import annotations

from abc import ABC
from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeProjection,
    CellEdgeRevisionRef,
    CellGraphEdge,
    CellGraphNode,
    CreateCellEdgeMutation,
    ReviseCellEdgeMutation,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import (
    BrainCellDataContractError,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ._cell_edges_common import (
    lock_source_cell_lifecycle,
    scope_allows,
    visible,
)
from .base import PostgresStoreBase
from .helpers import PgConnection, fetch_all


class PostgresCellEdgeProjectionLayer(PostgresStoreBase, ABC):
    @staticmethod
    def _projection(row: object) -> CellEdgeProjection:
        """Project an internal join row without admitting storage-only columns."""
        try:
            if not isinstance(row, dict):
                raise TypeError("CellEdge row is not a mapping")
            return CellEdgeProjection.model_validate(
                {
                    "tenant_id": row["tenant_id"],
                    "edge_id": row["edge_id"],
                    "revision_id": row["revision_id"],
                    "revision_number": row["revision_number"],
                    "source_cell_id": row["source_cell_id"],
                    "target_cell_id": row["target_cell_id"],
                    "relation": row["relation"],
                    "weight": row["weight"],
                    "evidence_refs": row["evidence_refs"],
                    "review": row["review"],
                    "origin": row["origin"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise BrainCellDataContractError("stored CellEdge revision is invalid") from exc

    async def _replay_projection_matches_revision(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        mutation: CreateCellEdgeMutation | ReviseCellEdgeMutation,
        projection: CellEdgeProjection,
    ) -> bool:
        rows = await fetch_all(
            conn,
            """
            SELECT tenant_id, edge_id, revision_id, revision_number, source_cell_id,
                   target_cell_id, relation, weight, evidence_refs, review, origin, created_at
            FROM cell_edge_revisions
            WHERE tenant_id = %(tenant_id)s AND edge_id = %(edge_id)s
              AND revision_id = %(revision_id)s
            """,
            {
                "tenant_id": tenant_id,
                "edge_id": str(projection.edge_id),
                "revision_id": str(projection.revision_id),
            },
        )
        if not rows:
            return False
        stored = self._projection({**rows[0], "updated_at": rows[0]["created_at"]})
        if stored != projection:
            return False
        if isinstance(mutation, ReviseCellEdgeMutation) and (
            projection.revision_id != mutation.expected_revision_id
        ):
            predecessors = await fetch_all(
                conn,
                """
                SELECT revision_number FROM cell_edge_revisions
                WHERE tenant_id = %(tenant_id)s AND edge_id = %(edge_id)s
                  AND revision_id = %(revision_id)s
                """,
                {
                    "tenant_id": tenant_id,
                    "edge_id": str(projection.edge_id),
                    "revision_id": str(mutation.expected_revision_id),
                },
            )
            if (
                not predecessors
                or predecessors[0].get("revision_number") != projection.revision_number - 1
            ):
                return False
        return True

    @staticmethod
    def _graph_node(row: JsonDict) -> CellGraphNode:
        try:
            return CellGraphNode.model_validate(
                {
                    "cell_id": row["id"],
                    "cell_kind": row["cell_kind"],
                    "scope_path": row["scope_path"],
                    "source_type": row["source_type"],
                    "visibility": row["visibility"],
                    "display_label": row["title"],
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise BrainCellDataContractError("stored CellEdge node is invalid") from exc

    @staticmethod
    def _graph_edge(row: JsonDict, *, depth: int) -> CellGraphEdge:
        try:
            return CellGraphEdge.model_validate(
                {
                    "edge_id": row["edge_id"],
                    "revision_id": row["revision_id"],
                    "content_hash": row["content_hash"],
                    "source_cell_id": str(row["source_cell_id"]),
                    "target_cell_id": str(row["target_cell_id"]),
                    "relation": row["relation"],
                    "weight": row["weight"],
                    "depth": depth,
                    "evidence_refs": row["evidence_refs"],
                    "review": row["review"],
                    "origin": row["origin"],
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise BrainCellDataContractError("stored CellEdge edge is invalid") from exc

    async def _current(
        self, conn: PgConnection, *, tenant_id: str, edge_id: str
    ) -> JsonDict | None:
        rows = await fetch_all(
            conn,
            """
            SELECT e.tenant_id, e.edge_id, e.current_revision_id, e.updated_at,
                   r.revision_id, r.revision_number, r.source_cell_id, r.target_cell_id,
                   r.relation, r.weight, r.evidence_refs, r.review, r.origin,
                   r.content_hash, r.created_at
            FROM cell_edges e
            JOIN cell_edge_revisions r
              ON r.tenant_id = e.tenant_id AND r.edge_id = e.edge_id
             AND r.revision_id = e.current_revision_id
            WHERE e.tenant_id = %(tenant_id)s AND e.edge_id = %(edge_id)s
            """,
            {"tenant_id": tenant_id, "edge_id": edge_id},
        )
        return rows[0] if rows else None

    async def get_cell_edge_revision(
        self,
        *,
        tenant_id: str,
        user_id: str,
        reference: CellEdgeRevisionRef,
        project_id: str | None = None,
        scope: SearchScope | None = None,
    ) -> CellEdgeProjection | None:
        """Read one exact current, endpoint-visible CellEdge revision."""
        if project_id == "":
            return None
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            row = await self._current(conn, tenant_id=tenant_id, edge_id=str(reference.edge_id))
            if (
                row is None
                or row.get("revision_id") != str(reference.revision_id)
                or row.get("content_hash") != reference.content_hash
                or not await self._cell_visible(
                    conn,
                    tenant_id=tenant_id,
                    cell_id=str(row["source_cell_id"]),
                    user_id=user_id,
                    scope=scope,
                )
                or not await self._cell_visible(
                    conn,
                    tenant_id=tenant_id,
                    cell_id=str(row["target_cell_id"]),
                    user_id=user_id,
                    scope=scope,
                )
            ):
                return None
            try:
                return self._projection(row)
            except BrainCellDataContractError:
                return None

    async def _cell_visible(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        cell_id: str,
        user_id: str | None,
        scope: SearchScope | None = None,
        lock: bool = False,
    ) -> bool:
        rows = await fetch_all(
            conn,
            "SELECT id::text AS id, user_id, cell_kind, source_type, scope_path::text AS scope_path, "
            "visibility, title, source_id, source_revision_id::text AS source_revision_id FROM cells "
            "WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s AND " + CELL_CURRENTNESS_SQL,
            {"tenant_id": tenant_id, "cell_id": cell_id},
        )
        if (
            not rows
            or not visible(rows[0], user_id)
            or (scope is not None and not scope_allows(scope, rows[0].get("scope_path")))
        ):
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
                "SELECT id::text AS id, user_id, cell_kind, source_type, scope_path::text AS scope_path, "
                "visibility, title FROM cells "
                "WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s AND " + CELL_CURRENTNESS_SQL,
                {"tenant_id": tenant_id, "cell_id": cell_id},
            )
            if not rows or not visible(rows[0], user_id):
                return False
        row = rows[0]
        try:
            if str(UUID(cell_id)) != cell_id:
                return False
            CellGraphNode.model_validate(
                {
                    "cell_id": cell_id,
                    "cell_kind": row.get("cell_kind"),
                    "scope_path": row.get("scope_path"),
                    "source_type": row.get("source_type"),
                    "visibility": row.get("visibility"),
                    "display_label": row.get("title"),
                }
            )
        except (TypeError, ValueError):
            return False
        return True

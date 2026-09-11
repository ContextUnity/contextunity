"""SQLite CellEdge projection and authorized-node loading."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeBatchItem,
    CellEdgeProjection,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellGraphEdge,
    CellGraphNode,
    CreateCellEdgeMutation,
    ReviseCellEdgeMutation,
    cell_edge_revision_content_hash,
    validate_cell_edge_command_replay,
)
from contextunity.core.search_cells import SearchScope
from pydantic import TypeAdapter

from contextunity.brain.core.exceptions import (
    BrainCellDataContractError,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ._cell_edges_common import (
    cell_visible,
    scope_allows,
    stored_time,
)
from .codecs import json_loads
from .connection import SqliteConnectionMixin

_CELL_GRAPH_EDGE_BATCH = TypeAdapter(tuple[CellGraphEdge, ...])
_CELL_GRAPH_NODE_BATCH = TypeAdapter(tuple[CellGraphNode, ...])


class SqliteCellEdgeProjectionLayer(SqliteConnectionMixin):
    def _projection(
        self,
        *,
        tenant_id: str,
        edge_id: str,
        revision_id: str,
        revision_number: int,
        source_cell_id: str,
        target_cell_id: str,
        relation: str,
        weight: float,
        evidence_refs: str,
        review: str,
        origin: str,
        created_at: datetime,
        updated_at: datetime,
    ) -> CellEdgeProjection:
        try:
            return CellEdgeProjection.model_validate(
                {
                    "tenant_id": tenant_id,
                    "edge_id": edge_id,
                    "revision_id": revision_id,
                    "revision_number": revision_number,
                    "source_cell_id": source_cell_id,
                    "target_cell_id": target_cell_id,
                    "relation": relation,
                    "weight": weight,
                    "evidence_refs": json_loads(evidence_refs),
                    "review": json_loads(review),
                    "origin": origin,
                    "created_at": created_at,
                    "updated_at": updated_at,
                }
            )
        except (TypeError, ValueError) as exc:
            raise BrainCellDataContractError("stored CellEdge revision is invalid") from exc

    @staticmethod
    def _state_digest(content: CellEdgeRevisionContent) -> str:
        return cell_edge_revision_content_hash(content)

    def _projection_from_row(self, row: sqlite3.Row) -> CellEdgeProjection:
        return self._projection(
            tenant_id=str(row["tenant_id"]),
            edge_id=str(row["edge_id"]),
            revision_id=str(row["revision_id"]),
            revision_number=int(row["revision_number"]),
            source_cell_id=str(row["source_cell_id"]),
            target_cell_id=str(row["target_cell_id"]),
            relation=str(row["relation"]),
            weight=float(row["weight"]),
            evidence_refs=str(row["evidence_refs"]),
            review=str(row["review"]),
            origin=str(row["origin"]),
            created_at=stored_time(row["created_at"]),
            updated_at=stored_time(row["updated_at"]),
        )

    def _command_projection(
        self,
        db: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        tenant_id: str,
        mutation: CreateCellEdgeMutation | ReviseCellEdgeMutation,
    ) -> CellEdgeProjection:
        payload = json_loads(str(row["result_payload"]))
        projection = validate_cell_edge_command_replay(
            mutation,
            format_version=row["format_version"],
            canonical_payload_bytes=row["canonical_payload_bytes"],
            semantic_digest=row["semantic_digest"],
            decision=row["decision"],
            result_payload=payload,
        )
        revision = db.execute(
            "SELECT tenant_id, edge_id, revision_id, revision_number, source_cell_id, "
            "target_cell_id, relation, weight, evidence_refs, review, origin, created_at "
            "FROM cell_edge_revisions WHERE tenant_id = ? AND edge_id = ? AND revision_id = ?",
            (tenant_id, str(projection.edge_id), str(projection.revision_id)),
        ).fetchone()
        if revision is None:
            raise ValueError("stored CellEdge command revision is missing")
        stored = self._projection(
            tenant_id=str(revision["tenant_id"]),
            edge_id=str(revision["edge_id"]),
            revision_id=str(revision["revision_id"]),
            revision_number=int(revision["revision_number"]),
            source_cell_id=str(revision["source_cell_id"]),
            target_cell_id=str(revision["target_cell_id"]),
            relation=str(revision["relation"]),
            weight=float(revision["weight"]),
            evidence_refs=str(revision["evidence_refs"]),
            review=str(revision["review"]),
            origin=str(revision["origin"]),
            created_at=stored_time(revision["created_at"]),
            updated_at=stored_time(revision["created_at"]),
        )
        if stored != projection:
            raise ValueError("stored CellEdge command revision is inconsistent")
        if isinstance(mutation, ReviseCellEdgeMutation) and (
            projection.revision_id != mutation.expected_revision_id
        ):
            predecessor = db.execute(
                "SELECT revision_number FROM cell_edge_revisions "
                "WHERE tenant_id = ? AND edge_id = ? AND revision_id = ?",
                (tenant_id, str(projection.edge_id), str(mutation.expected_revision_id)),
            ).fetchone()
            if (
                predecessor is None
                or int(predecessor["revision_number"]) != projection.revision_number - 1
            ):
                raise ValueError("stored CellEdge command predecessor is inconsistent")
        return projection

    @staticmethod
    def _command_item(index: int, projection: CellEdgeProjection) -> CellEdgeBatchItem:
        return CellEdgeBatchItem(input_index=index, status="no_change", edge=projection)

    def _load_current_edge(
        self, db: sqlite3.Connection, *, tenant_id: str, edge_id: str
    ) -> sqlite3.Row | None:
        return db.execute(
            "SELECT e.tenant_id, e.edge_id, e.current_revision_id, e.updated_at, "
            "r.revision_id, r.revision_number, r.source_cell_id, r.target_cell_id, "
            "r.relation, r.weight, r.evidence_refs, r.review, r.origin, r.content_hash, "
            "r.created_at FROM cell_edges e JOIN cell_edge_revisions r "
            "ON r.tenant_id = e.tenant_id AND r.edge_id = e.edge_id "
            "AND r.revision_id = e.current_revision_id "
            "WHERE e.tenant_id = ? AND e.edge_id = ?",
            (tenant_id, edge_id),
        ).fetchone()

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
        with self._get_connection() as db:
            row = self._load_current_edge(db, tenant_id=tenant_id, edge_id=str(reference.edge_id))
            if (
                row is None
                or str(row["revision_id"]) != str(reference.revision_id)
                or str(row["content_hash"]) != reference.content_hash
                or not self._endpoint_is_visible(
                    db,
                    tenant_id=tenant_id,
                    cell_id=str(row["source_cell_id"]),
                    user_id=user_id,
                    scope=scope,
                )
                or not self._endpoint_is_visible(
                    db,
                    tenant_id=tenant_id,
                    cell_id=str(row["target_cell_id"]),
                    user_id=user_id,
                    scope=scope,
                )
            ):
                return None
            try:
                return self._projection_from_row(row)
            except (TypeError, ValueError, BrainCellDataContractError):
                return None

    def _endpoint_is_visible(
        self,
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        cell_id: str,
        user_id: str | None,
        scope: SearchScope | None = None,
    ) -> bool:
        row = db.execute(
            "SELECT id, user_id, cell_kind, source_type, scope_path, visibility, title "
            "FROM cells WHERE tenant_id = ? AND id = ? "
            f"AND {CELL_CURRENTNESS_SQL}",
            (tenant_id, cell_id),
        ).fetchone()
        if (
            row is None
            or not cell_visible(row, user_id)
            or (scope is not None and not scope_allows(scope, row["scope_path"]))
        ):
            return False
        try:
            if str(UUID(cell_id)) != cell_id:
                return False
            CellGraphNode.model_validate(
                {
                    "cell_id": cell_id,
                    "cell_kind": row["cell_kind"],
                    "scope_path": row["scope_path"],
                    "source_type": row["source_type"],
                    "visibility": row["visibility"],
                    "display_label": row["title"],
                }
            )
        except (TypeError, ValueError):
            return False
        return True

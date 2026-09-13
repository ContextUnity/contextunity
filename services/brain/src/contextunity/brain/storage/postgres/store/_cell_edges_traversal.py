"""PostgreSQL CellEdge bounded traversal."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.cell_edges import (
    CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    CellGraphEdge,
    CellGraphTraversal,
    CellRelation,
    TraverseCellGraphInput,
)
from psycopg import Error as PsycopgError

from contextunity.brain.core.exceptions import (
    BrainStorageError,
)
from contextunity.brain.storage.currentness import cell_currentness_sql

if TYPE_CHECKING:
    from contextunity.brain.search_cells import AuthorizedSearchScope

from ._cell_edges_common import (
    scope_allows,
    scope_sql,
    visibility_sql,
    visible,
)
from ._cell_edges_revise import PostgresCellEdgeReviseLayer
from .helpers import fetch_all


class PostgresCellEdgeTraversalLayer(PostgresCellEdgeReviseLayer):
    async def traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal:
        try:
            return await self._traverse_cell_graph(
                authorized_scope=authorized_scope,
                project_id=project_id,
                request=request,
                allowed_relations=allowed_relations,
            )
        except PsycopgError as exc:
            raise BrainStorageError("CellEdge traversal backend is unavailable") from exc

    async def _traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal:
        source_scope, source_scope_params = scope_sql("s", authorized_scope.scope, "source_scope")
        target_scope, target_scope_params = scope_sql("t", authorized_scope.scope, "target_scope")
        source_currentness = cell_currentness_sql("s")
        target_currentness = cell_currentness_sql("t")
        async with await self.tenant_connection(
            authorized_scope.tenant_id, user_id=authorized_scope.user_id
        ) as conn:
            frontier = {str(cell_id) for cell_id in request.entrypoint_ids}
            node_ids = set(frontier)
            edges: list[CellGraphEdge] = []
            truncated = False
            seen_edges: set[str] = set()
            candidate_count = 0
            for depth in range(1, request.max_hops + 1):
                if not frontier:
                    break
                next_frontier: set[str] = set()
                after_edge_id: str | None = None
                while True:
                    remaining_candidates = CELL_EDGE_MAX_TRAVERSAL_RESULTS - candidate_count
                    page_limit = min(
                        request.limit - len(edges) + 1,
                        remaining_candidates + 1,
                    )
                    rows = await fetch_all(
                        conn,
                        f"""
                        SELECT e.edge_id, r.revision_id, r.content_hash, r.source_cell_id, r.target_cell_id,
                               r.relation, r.weight, r.evidence_refs, r.review, r.origin
                        FROM cell_edges e
                        JOIN cell_edge_revisions r
                          ON r.tenant_id = e.tenant_id AND r.edge_id = e.edge_id
                         AND r.revision_id = e.current_revision_id
                        JOIN cells s ON s.tenant_id = e.tenant_id AND s.id = e.source_cell_id
                        JOIN cells t ON t.tenant_id = e.tenant_id AND t.id = e.target_cell_id
                        WHERE e.tenant_id = %(tenant_id)s
                          AND e.source_cell_id = ANY(%(frontier)s)
                          AND e.relation = ANY(%(relations)s)
                          AND (%(after_edge_id)s::uuid IS NULL
                               OR e.edge_id > %(after_edge_id)s::uuid)
                          AND {source_scope} AND {target_scope}
                          AND {source_currentness} AND {target_currentness}
                          AND {visibility_sql("s")} AND {visibility_sql("t")}
                        ORDER BY e.edge_id
                        LIMIT %(limit)s
                        """,
                        {
                            "tenant_id": authorized_scope.tenant_id,
                            "user_id": authorized_scope.user_id,
                            "frontier": sorted(frontier),
                            "relations": [relation.value for relation in allowed_relations],
                            "after_edge_id": after_edge_id,
                            "limit": page_limit,
                            **source_scope_params,
                            **target_scope_params,
                        },
                    )
                    if not rows:
                        break
                    if len(rows) > remaining_candidates:
                        raise BrainStorageError("CellEdge traversal candidate budget exceeded")
                    candidate_count += len(rows)
                    after_edge_id = str(rows[-1]["edge_id"])
                    for row in rows:
                        edge_id = str(row["edge_id"])
                        if edge_id in seen_edges:
                            continue
                        edge = self._graph_edge(row, depth=depth)
                        owner_refs = (
                            edge.evidence_refs
                            if edge.review.review_ref is None
                            else (*edge.evidence_refs, edge.review.review_ref)
                        )
                        if not await self.resolve_cell_edge_evidence(
                            conn,
                            tenant_id=authorized_scope.tenant_id,
                            user_id=authorized_scope.user_id,
                            project_id=project_id,
                            refs=owner_refs,
                        ):
                            continue
                        if len(edges) == request.limit:
                            truncated = True
                            break
                        target_id = str(row["target_cell_id"])
                        edges.append(edge)
                        seen_edges.add(edge_id)
                        next_frontier.add(target_id)
                    if truncated or len(rows) < page_limit:
                        break
                next_hop = next_frontier - node_ids
                node_ids.update(next_frontier)
                if truncated:
                    break
                frontier = next_hop
            node_rows = await fetch_all(
                conn,
                f"""
                SELECT id, cell_kind, source_type, scope_path::text AS scope_path, visibility, title, user_id
                FROM cells WHERE tenant_id = %(tenant_id)s AND id = ANY(%(cell_ids)s)
                  AND {cell_currentness_sql("cells")}
                """,
                {"tenant_id": authorized_scope.tenant_id, "cell_ids": sorted(node_ids)},
            )
        nodes = tuple(
            self._graph_node(row)
            for row in sorted(node_rows, key=lambda item: str(item["id"]))
            if scope_allows(authorized_scope.scope, row.get("scope_path"))
            and visible(row, authorized_scope.user_id)
        )
        return CellGraphTraversal(nodes=nodes, edges=tuple(edges), truncated=truncated)

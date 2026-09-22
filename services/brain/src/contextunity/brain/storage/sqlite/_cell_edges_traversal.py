"""SQLite CellEdge bounded traversal."""

from __future__ import annotations

import sqlite3

from contextunity.core.cell_edges import (
    CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    CellGraphEdge,
    CellGraphNode,
    CellGraphTraversal,
    CellRelation,
    TraverseCellGraphInput,
)
from contextunity.core.search_cells import SearchScope
from pydantic import TypeAdapter

from contextunity.brain.core.exceptions import (
    BrainCellDataContractError,
    BrainStorageError,
)
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.currentness import cell_currentness_sql

from ._cell_edges_common import cell_visible, scope_allows
from ._cell_edges_mutations import SqliteCellEdgeMutationLayer
from .codecs import json_loads

_CELL_GRAPH_EDGE_BATCH = TypeAdapter(tuple[CellGraphEdge, ...])
_CELL_GRAPH_NODE_BATCH = TypeAdapter(tuple[CellGraphNode, ...])
_EDGE_PROJECTION_COLUMNS = (
    "SELECT e.edge_id, r.revision_id, r.content_hash, r.source_cell_id, r.target_cell_id, "
    "r.relation, r.weight, r.evidence_refs, r.review, r.origin, "
    "source_node.id AS source_node_id, source_node.cell_kind AS source_node_cell_kind, "
    "source_node.source_type AS source_node_source_type, source_node.scope_path AS source_node_scope_path, "
    "source_node.visibility AS source_node_visibility, source_node.title AS source_node_title, "
    "target_node.id AS target_node_id, target_node.cell_kind AS target_node_cell_kind, "
    "target_node.source_type AS target_node_source_type, target_node.scope_path AS target_node_scope_path, "
    "target_node.visibility AS target_node_visibility, target_node.title AS target_node_title "
)
_EDGE_AUTHORIZATION_JOINS = (
    "JOIN cell_edge_revisions r ON r.tenant_id = e.tenant_id "
    "AND r.edge_id = e.edge_id AND r.revision_id = e.current_revision_id "
    "JOIN cells source_node ON source_node.tenant_id = e.tenant_id AND source_node.id = e.source_cell_id "
    "JOIN cells target_node ON target_node.tenant_id = e.tenant_id AND target_node.id = e.target_cell_id "
)


class SqliteCellEdgeTraversalLayer(SqliteCellEdgeMutationLayer):
    def _load_authorized_nodes(
        self,
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str | None,
        scope: SearchScope,
        cell_ids: set[str],
    ) -> dict[str, CellGraphNode]:
        if not cell_ids:
            return {}
        placeholders = ", ".join("?" for _ in cell_ids)
        rows = db.execute(
            "SELECT id, user_id, cell_kind, source_type, scope_path, visibility, title "
            f"FROM cells WHERE tenant_id = ? AND id IN ({placeholders}) "
            f"AND {cell_currentness_sql('cells')}",
            (tenant_id, *sorted(cell_ids)),
        ).fetchall()
        nodes: dict[str, CellGraphNode] = {}
        for row in rows:
            scope_path = row["scope_path"]
            if not isinstance(scope_path, str) or not scope_allows(scope, scope_path):
                continue
            if not cell_visible(row, user_id):
                continue
            cell_id = row["id"]
            if not isinstance(cell_id, str):
                raise BrainCellDataContractError("CellEdge node id is invalid")
            try:
                nodes[cell_id] = CellGraphNode.model_validate(
                    {
                        "cell_id": cell_id,
                        "cell_kind": row["cell_kind"],
                        "scope_path": scope_path,
                        "source_type": row["source_type"],
                        "visibility": row["visibility"],
                        "display_label": row["title"],
                    }
                )
            except (TypeError, ValueError) as exc:
                raise BrainCellDataContractError("stored CellEdge node is invalid") from exc
        return nodes

    @staticmethod
    def _authorized_edge_node_payload(
        row: sqlite3.Row,
        *,
        endpoint: str,
        expected_cell_id: str,
    ) -> dict[str, object]:
        node_id = row[f"{endpoint}_node_id"]
        if node_id != expected_cell_id:
            raise BrainCellDataContractError("stored CellEdge endpoint is invalid")
        return {
            "cell_id": node_id,
            "cell_kind": row[f"{endpoint}_node_cell_kind"],
            "scope_path": row[f"{endpoint}_node_scope_path"],
            "source_type": row[f"{endpoint}_node_source_type"],
            "visibility": row[f"{endpoint}_node_visibility"],
            "display_label": row[f"{endpoint}_node_title"],
        }

    @staticmethod
    def _decode_edge_json_batch(rows: list[sqlite3.Row]) -> list[tuple[object, object]]:
        fragments: list[str] = []
        for row in rows:
            evidence_refs = row["evidence_refs"]
            review = row["review"]
            if not isinstance(evidence_refs, str) or not isinstance(review, str):
                raise BrainCellDataContractError("stored CellEdge JSON is invalid")
            fragments.append(f"[{evidence_refs},{review}]")
        values = json_loads(f"[{','.join(fragments)}]")
        if not isinstance(values, list) or len(values) != len(rows):
            raise BrainCellDataContractError("stored CellEdge JSON is invalid")
        decoded: list[tuple[object, object]] = []
        for value in values:
            if not isinstance(value, list) or len(value) != 2:
                raise BrainCellDataContractError("stored CellEdge JSON is invalid")
            decoded.append((value[0], value[1]))
        return decoded

    @staticmethod
    def _load_outgoing_current_edges(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str | None,
        scope: SearchScope,
        source_ids: set[str],
        relation_values: tuple[str, ...],
        after_edge_id: str | None,
        limit: int,
        use_fast_probe: bool = False,
    ) -> list[sqlite3.Row]:
        if not source_ids or not relation_values or limit < 1:
            return []
        sources = ", ".join("?" for _ in source_ids)
        relations = ", ".join("?" for _ in relation_values)

        def scope_predicate(alias: str) -> tuple[str, tuple[object, ...]]:
            if scope.mode == "tenant":
                return "1 = 1", ()
            if scope.path is None:
                return "0 = 1", ()
            if scope.mode == "exact":
                return f"{alias}.scope_path = ?", (scope.path,)
            if scope.max_depth is None:
                return "0 = 1", ()
            max_segments = len(scope.path.split(".")) + scope.max_depth
            return (
                f"({alias}.scope_path = ? OR "
                f"(substr({alias}.scope_path, 1, length(?) + 1) = ? || '.' AND "
                f"length({alias}.scope_path) - length(replace({alias}.scope_path, '.', '')) + 1 <= ?))",
                (scope.path, scope.path, scope.path, max_segments),
            )

        source_scope_sql, source_scope_params = scope_predicate("source_node")
        target_scope_sql, target_scope_params = scope_predicate("target_node")
        source_currentness = cell_currentness_sql("source_node")
        target_currentness = cell_currentness_sql("target_node")
        visibility_sql = (
            "({alias}.visibility IN ('tenant', 'public') OR "
            "({alias}.visibility = 'private' AND ? IS NOT NULL AND {alias}.user_id = ?))"
        )
        if after_edge_id is None:
            cursor_sql = ""
            cursor_params: tuple[object, ...] = ()
        else:
            cursor_sql = "AND e.edge_id > ? "
            cursor_params = (after_edge_id,)
        if use_fast_probe:
            raw_rows = db.execute(
                "WITH raw_edge AS MATERIALIZED ("
                "SELECT e.tenant_id, e.edge_id FROM cell_edges AS e "
                "INDEXED BY idx_cell_edges_tenant_relation_edge_source "
                f"WHERE e.tenant_id = ? AND e.source_cell_id IN ({sources}) "
                f"AND e.relation IN ({relations}) {cursor_sql}"
                "ORDER BY e.edge_id LIMIT 1"
                ") " + _EDGE_PROJECTION_COLUMNS + "FROM raw_edge JOIN cell_edges AS e "
                "ON e.tenant_id = raw_edge.tenant_id AND e.edge_id = raw_edge.edge_id "
                + _EDGE_AUTHORIZATION_JOINS
                + f"WHERE {visibility_sql.format(alias='source_node')} AND ({source_scope_sql}) "
                f"AND {visibility_sql.format(alias='target_node')} AND ({target_scope_sql}) "
                f"AND {source_currentness} AND {target_currentness}",
                (
                    tenant_id,
                    *sorted(source_ids),
                    *relation_values,
                    *cursor_params,
                    user_id,
                    user_id,
                    *source_scope_params,
                    user_id,
                    user_id,
                    *target_scope_params,
                ),
            ).fetchall()
            if raw_rows:
                return list(raw_rows)
        return list(
            db.execute(
                _EDGE_PROJECTION_COLUMNS
                + "FROM cell_edges AS e INDEXED BY idx_cell_edges_source_relation_edge "
                + _EDGE_AUTHORIZATION_JOINS
                + f"WHERE e.tenant_id = ? AND e.source_cell_id IN ({sources}) "
                f"AND e.relation IN ({relations}) "
                f"{cursor_sql}"
                f"AND {visibility_sql.format(alias='source_node')} AND ({source_scope_sql}) "
                f"AND {visibility_sql.format(alias='target_node')} AND ({target_scope_sql}) "
                f"AND {source_currentness} AND {target_currentness} "
                "ORDER BY e.edge_id LIMIT ?",
                (
                    tenant_id,
                    *sorted(source_ids),
                    *relation_values,
                    *cursor_params,
                    user_id,
                    user_id,
                    *source_scope_params,
                    user_id,
                    user_id,
                    *target_scope_params,
                    limit,
                ),
            ).fetchall()
        )

    async def traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal:
        """Traverse only current revisions whose two endpoint Cells are authorized."""
        try:
            return self._traverse_cell_graph(
                authorized_scope=authorized_scope,
                project_id=project_id,
                request=request,
                allowed_relations=allowed_relations,
            )
        except sqlite3.Error as exc:
            raise BrainStorageError("CellEdge traversal backend is unavailable") from exc
        except BrainCellDataContractError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise BrainCellDataContractError("stored CellEdge traversal is invalid") from exc

    def _traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal:
        scope = authorized_scope.scope
        tenant_id = authorized_scope.tenant_id
        user_id = authorized_scope.user_id
        with self._get_connection(load_vector=False) as db:
            entrypoint_ids = {str(cell_id) for cell_id in request.entrypoint_ids}
            allowed_nodes = self._load_authorized_nodes(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                scope=scope,
                cell_ids=entrypoint_ids,
            )
            frontier = set(allowed_nodes)
            node_ids = set(allowed_nodes)
            node_cache = dict(allowed_nodes)
            edges: list[CellGraphEdge] = []
            seen_edges: set[str] = set()
            candidate_count = 0
            truncated = False
            relation_values = tuple(relation.value for relation in allowed_relations)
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
                    rows = self._load_outgoing_current_edges(
                        db,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        scope=scope,
                        source_ids=frontier,
                        relation_values=relation_values,
                        after_edge_id=after_edge_id,
                        limit=page_limit,
                        use_fast_probe=len(edges) == request.limit,
                    )
                    if not rows:
                        break
                    if len(rows) > remaining_candidates:
                        raise BrainStorageError("CellEdge traversal candidate budget exceeded")
                    candidate_count += len(rows)
                    after_edge_id = str(rows[-1]["edge_id"])
                    candidate_rows = [row for row in rows if str(row["edge_id"]) not in seen_edges]
                    decoded_rows = self._decode_edge_json_batch(candidate_rows)
                    node_payloads: dict[str, dict[str, object]] = {}
                    edge_payloads: list[dict[str, object]] = []
                    for row, (evidence_refs, review) in zip(
                        candidate_rows, decoded_rows, strict=True
                    ):
                        source_id = str(row["source_cell_id"])
                        target_id = str(row["target_cell_id"])
                        if source_id not in node_cache and source_id not in node_payloads:
                            node_payloads[source_id] = self._authorized_edge_node_payload(
                                row, endpoint="source", expected_cell_id=source_id
                            )
                        if target_id not in node_cache and target_id not in node_payloads:
                            node_payloads[target_id] = self._authorized_edge_node_payload(
                                row, endpoint="target", expected_cell_id=target_id
                            )
                        edge_payloads.append(
                            {
                                "edge_id": row["edge_id"],
                                "revision_id": row["revision_id"],
                                "content_hash": row["content_hash"],
                                "source_cell_id": source_id,
                                "target_cell_id": target_id,
                                "relation": row["relation"],
                                "weight": row["weight"],
                                "depth": depth,
                                "evidence_refs": evidence_refs,
                                "review": review,
                                "origin": row["origin"],
                            }
                        )
                    try:
                        projected_nodes = _CELL_GRAPH_NODE_BATCH.validate_python(
                            tuple(node_payloads.values())
                        )
                        projected_edges = _CELL_GRAPH_EDGE_BATCH.validate_python(
                            tuple(edge_payloads)
                        )
                    except (TypeError, ValueError) as exc:
                        raise BrainCellDataContractError(
                            "stored CellEdge traversal is invalid"
                        ) from exc
                    node_cache.update((str(node.cell_id), node) for node in projected_nodes)
                    for row, edge in zip(candidate_rows, projected_edges, strict=True):
                        edge_id = str(row["edge_id"])
                        source_id = str(edge.source_cell_id)
                        target_id = str(edge.target_cell_id)
                        owner_refs = (
                            edge.evidence_refs
                            if edge.review.review_ref is None
                            else (*edge.evidence_refs, edge.review.review_ref)
                        )
                        if owner_refs and not self.resolve_cell_edge_evidence(
                            db,
                            tenant_id=tenant_id,
                            user_id=user_id,
                            project_id=project_id,
                            refs=owner_refs,
                        ):
                            continue
                        if len(edges) == request.limit:
                            truncated = True
                            break
                        seen_edges.add(edge_id)
                        edges.append(edge)
                        next_frontier.add(target_id)
                    if truncated or len(rows) < page_limit:
                        break
                next_hop = next_frontier - node_ids
                node_ids.update(next_frontier)
                if truncated:
                    break
                frontier = next_hop
        return CellGraphTraversal(
            nodes=tuple(node_cache[cell_id] for cell_id in sorted(node_ids)),
            edges=tuple(edges),
            truncated=truncated,
        )

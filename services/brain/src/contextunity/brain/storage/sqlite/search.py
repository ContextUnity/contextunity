"""Hybrid search (SQLite + sqlite-vec implementation).

Contract-compatible with ``postgres/store/search.py``.
Uses sqlite-vec for vector distance and LIKE for text fallback.
Returns ``SearchResult`` models in the same shape as Postgres.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger

from .codecs import json_loads, vec_to_bytes
from .connection import SqliteConnectionMixin

logger = get_contextunit_logger(__name__)


class SearchMixin(SqliteConnectionMixin):
    """SQLite hybrid search matching Postgres contract."""

    async def hybrid_search(
        self,
        *,
        query_text: str,
        query_vec: list[float],
        tenant_id: str,
        candidate_k: int = 50,
        limit: int = 8,
        scope: Any | None = None,
        source_types: list[str] | None = None,
        user_id: str | None = None,
        fusion: str = "weighted",
        rrf_k: int = 60,
        vector_weight: float = 0.8,
        text_weight: float = 0.2,
        **_: Any,
    ) -> list[Any]:
        """Hybrid vector + text search with configurable fusion.

        Local approximation:
        - Vector search via sqlite-vec ``vec_distance_L2``
        - Text search via SQLite ``LIKE`` (no tsvector/trigrams)
        - Results fused using weighted sum or RRF
        """
        from contextunity.brain.storage.postgres.models import GraphNode, SearchResult

        if not tenant_id or candidate_k <= 0 or limit <= 0:
            return []

        vec_hits: dict[str, float] = {}
        text_hits: dict[str, float] = {}

        with self._get_connection() as db:
            # Vector search (if sqlite-vec available)
            if self.has_sqlite_vec() and query_vec:
                vec_params: list[Any] = [vec_to_bytes(query_vec), candidate_k]
                cursor = db.execute(
                    """
                    SELECT node_id, distance
                    FROM vec_knowledge_nodes
                    WHERE embedding MATCH ?
                    ORDER BY distance
                    LIMIT ?
                    """,
                    vec_params,
                )
                for row in cursor.fetchall():
                    # Filter by tenant via join
                    node_id = row["node_id"]
                    dist = float(row["distance"])
                    vec_hits[node_id] = 1.0 / (1.0 + dist)

                # Post-filter by tenant/scope/source_type
                if vec_hits:
                    node_placeholders = ", ".join("?" for _ in vec_hits)
                    filter_q = f"""
                        SELECT id FROM knowledge_nodes
                        WHERE tenant_id = ? AND id IN ({node_placeholders})
                    """
                    filter_params: list[Any] = [tenant_id, *vec_hits.keys()]

                    if user_id:
                        filter_q += " AND (user_id = ? OR user_id IS NULL)"
                        filter_params.append(user_id)
                    if source_types:
                        st_ph = ", ".join("?" for _ in source_types)
                        filter_q += f" AND source_type IN ({st_ph})"
                        filter_params.extend(source_types)
                    if scope:
                        filter_q += " AND taxonomy_path LIKE ?"
                        filter_params.append(f"{scope.path}%")

                    cursor = db.execute(filter_q, filter_params)
                    valid_ids = {row["id"] for row in cursor.fetchall()}
                    vec_hits = {k: v for k, v in vec_hits.items() if k in valid_ids}

            # Text search (LIKE fallback)
            if query_text and query_text.strip():
                text_q = """
                    SELECT id FROM knowledge_nodes
                    WHERE tenant_id = ? AND node_kind = 'chunk'
                      AND (content LIKE ? OR keywords_text LIKE ? OR title LIKE ?)
                """
                like_pat = f"%{query_text.strip()}%"
                text_params: list[Any] = [tenant_id, like_pat, like_pat, like_pat]

                if user_id:
                    text_q += " AND (user_id = ? OR user_id IS NULL)"
                    text_params.append(user_id)

                text_q += " LIMIT ?"
                text_params.append(candidate_k)

                cursor = db.execute(text_q, text_params)
                for rank, row in enumerate(cursor.fetchall(), 1):
                    text_hits[row["id"]] = 1.0 / rank

            # Fuse results
            all_ids = set(vec_hits) | set(text_hits)
            if not all_ids:
                return []

            if fusion == "rrf":
                vec_rank = {rid: rank for rank, rid in enumerate(vec_hits.keys(), 1)}
                txt_rank = {rid: rank for rank, rid in enumerate(text_hits.keys(), 1)}
                scored = [
                    (rid, sum(1.0 / (rrf_k + r.get(rid, rrf_k * 10)) for r in [vec_rank, txt_rank]))
                    for rid in all_ids
                ]
            else:
                scored = [
                    (
                        rid,
                        vector_weight * vec_hits.get(rid, 0.0)
                        + text_weight * text_hits.get(rid, 0.0),
                    )
                    for rid in all_ids
                ]

            ranked = sorted(scored, key=lambda x: x[1], reverse=True)[:limit]

            # Fetch node data
            ranked_ids = [r[0] for r in ranked]
            node_placeholders = ", ".join("?" for _ in ranked_ids)
            cursor = db.execute(
                f"""
                SELECT id, node_kind, source_type, source_id, title,
                       content, struct_data, taxonomy_path, tenant_id, user_id
                FROM knowledge_nodes
                WHERE tenant_id = ? AND id IN ({node_placeholders})
                """,
                [tenant_id, *ranked_ids],
            )

            node_map: dict[str, GraphNode] = {}
            for row in cursor.fetchall():
                node_map[row["id"]] = GraphNode(
                    id=row["id"],
                    node_kind=row["node_kind"],
                    content=row["content"] or "",
                    source_type=row["source_type"],
                    source_id=row["source_id"],
                    title=row["title"],
                    metadata=json_loads(row["struct_data"]),
                    taxonomy_path=row["taxonomy_path"],
                    tenant_id=row["tenant_id"],
                    user_id=row["user_id"],
                )

        return [
            SearchResult(
                node=node_map[rid],
                score=score,
                vector_score=vec_hits.get(rid),
                text_score=text_hits.get(rid),
            )
            for rid, score in ranked
            if rid in node_map
        ]


__all__ = ["SearchMixin"]

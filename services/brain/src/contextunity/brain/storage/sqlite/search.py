"""Hybrid search (SQLite + sqlite-vec implementation).

Contract-compatible with ``postgres/store/search.py``.
Uses sqlite-vec for vector distance and LIKE for text fallback.
Returns ``CellSearchResult`` models in the same shape as Postgres.
"""

from __future__ import annotations

import sqlite3

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_float, as_str
from contextunity.core.search_cells import validate_cell_visibility
from contextunity.core.types import is_json_dict

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL
from contextunity.brain.storage.postgres.models import (
    CellSearchResult,
    PathMatch,
    ScopePath,
    StoredCell,
)

from .codecs import (
    LIKE_ESCAPE,
    escape_like,
    json_loads,
    sqlite_cell,
    token_match_sql,
    vec_to_bytes,
)
from .connection import SqliteConnectionMixin

logger = get_contextunit_logger(__name__)


def _scope_filter(
    scope: ScopePath, *, scope_match: PathMatch, max_depth: int | None
) -> tuple[str, list[object]]:
    if scope_match == "exact":
        return " AND scope_path = ?", [scope.path]
    if scope_match != "descendants":
        raise ValueError(f"unknown scope_match: {scope_match}")
    clause = " AND (scope_path = ? OR substr(scope_path, 1, length(?) + 1) = ? || '.')"
    params: list[object] = [scope.path, scope.path, scope.path]
    if max_depth is not None:
        clause = (
            " AND (scope_path = ? OR (substr(scope_path, 1, length(?) + 1) = ? || '.'"
            " AND (length(scope_path) - length(replace(scope_path, '.', '')))"
            " - (length(?) - length(replace(?, '.', ''))) <= ?))"
        )
        params = [scope.path, scope.path, scope.path, scope.path, scope.path, max_depth]
    return clause, params


def _visibility_filter(user_id: str | None) -> tuple[str, list[object]]:
    if user_id is None:
        return " AND visibility <> 'private'", []
    return (
        " AND (visibility IN ('tenant', 'public') OR (visibility = 'private' AND user_id = ?))",
        [user_id],
    )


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
        scope: ScopePath | None = None,
        scope_match: PathMatch = "descendants",
        max_depth: int | None = None,
        cell_kinds: list[str] | None = None,
        source_types: list[str] | None = None,
        user_id: str | None = None,
        metadata_filter: dict[str, str] | None = None,
        source_key_prefix: str | None = None,
        fusion: str = "weighted",
        rrf_k: int = 60,
        vector_weight: float = 0.8,
        text_weight: float = 0.2,
        current_only: bool = False,
        **_: object,
    ) -> list[CellSearchResult]:
        """Hybrid vector + text search with configurable fusion.

        Local approximation:
        - Vector search ranks the tenant's filtered Cells by exact sqlite-vec
          ``vec_distance_L2``; tenant, visibility, currentness, and caller
          filters apply before ``candidate_k``.
        - Text search splits ``query_text`` on whitespace and requires every
          distinct token (the first 32) as a literal, ASCII-case-insensitive
          substring of content, keywords, or title; ``%``, ``_``, and ``\\``
          match themselves (no tsvector/trigrams).
        - Results fused using weighted sum or RRF
        """
        if not tenant_id or candidate_k <= 0 or limit <= 0:
            return []

        vec_hits: dict[str, float] = {}
        text_hits: dict[str, float] = {}

        filter_q, filter_params = _visibility_filter(user_id)
        filter_q += f" AND {CELL_CURRENTNESS_SQL}"
        if cell_kinds:
            filter_q += f" AND cell_kind IN ({', '.join('?' for _ in cell_kinds)})"
            filter_params.extend(cell_kinds)
        if source_types:
            filter_q += f" AND source_type IN ({', '.join('?' for _ in source_types)})"
            filter_params.extend(source_types)
        if scope:
            scope_q, scope_params = _scope_filter(
                scope, scope_match=scope_match, max_depth=max_depth
            )
            filter_q += scope_q
            filter_params.extend(scope_params)
        for key, value in sorted((metadata_filter or {}).items()):
            filter_q += " AND json_extract(struct_data, ?) = ?"
            filter_params.extend([f"$.{key}", value])
        if source_key_prefix:
            filter_q += f" AND json_extract(struct_data, '$.source_key') LIKE ? {LIKE_ESCAPE}"
            filter_params.append(f"{escape_like(source_key_prefix)}%")

        with self._get_connection(load_vector=bool(query_vec)) as db:
            if self.has_sqlite_vec() and query_vec:
                # Exact distance scan over the tenant's filtered Cells: other
                # tenants' vectors never compete for the candidate window.
                cursor = db.execute(
                    f"""
                    SELECT cells.id AS id,
                           vec_distance_L2(vec_cells.embedding, ?) AS l2_distance
                    FROM cells CROSS JOIN vec_cells ON vec_cells.node_id = cells.id
                    WHERE tenant_id = ?{filter_q}
                    ORDER BY l2_distance, cells.id
                    LIMIT ?
                    """,
                    [vec_to_bytes(query_vec), tenant_id, *filter_params, candidate_k],
                )
                vec_rows: list[sqlite3.Row] = list(cursor.fetchall())
                for row in vec_rows:
                    dist_cell = sqlite_cell(row, "l2_distance")
                    dist = float(dist_cell) if isinstance(dist_cell, (int, float)) else 0.0
                    vec_hits[as_str(sqlite_cell(row, "id"))] = 1.0 / (1.0 + dist)

            token_q, token_params = token_match_sql(
                query_text, ("content", "keywords_text", "title")
            )
            if token_q:
                phrase = query_text.strip()
                phrase_pattern = f"%{escape_like(phrase)}%"
                cursor = db.execute(
                    f"""
                    SELECT id FROM cells
                    WHERE tenant_id = ?{token_q}{filter_q}
                    ORDER BY
                        CASE
                            WHEN lower(COALESCE(title, '')) = lower(?) THEN 0
                            WHEN lower(COALESCE(title, '')) LIKE lower(?) {LIKE_ESCAPE} THEN 1
                            WHEN lower(COALESCE(keywords_text, '')) LIKE lower(?) {LIKE_ESCAPE}
                                THEN 2
                            ELSE 3
                        END,
                        id
                    LIMIT ?
                    """,
                    [
                        tenant_id,
                        *token_params,
                        *filter_params,
                        phrase,
                        phrase_pattern,
                        phrase_pattern,
                        candidate_k,
                    ],
                )
                text_rows: list[sqlite3.Row] = list(cursor.fetchall())
                for rank, row in enumerate(text_rows, 1):
                    text_hits[as_str(sqlite_cell(row, "id"))] = 1.0 / rank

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

            ranked = sorted(scored, key=lambda x: (-x[1], x[0]))[:limit]

            # Fetch node data
            ranked_ids = [r[0] for r in ranked]
            node_placeholders = ", ".join("?" for _ in ranked_ids)
            projection_visibility_q, projection_visibility_params = _visibility_filter(user_id)
            cursor = db.execute(
                f"""
                SELECT id, cell_kind, source_type, source_ref, title,
                       content, struct_data, scope_path, content_hash, confidence,
                       visibility, tenant_id, user_id
                 FROM cells
                 WHERE tenant_id = ? AND id IN ({node_placeholders})
                 {projection_visibility_q}
                 AND {CELL_CURRENTNESS_SQL}
                 """,
                [tenant_id, *ranked_ids, *projection_visibility_params],
            )

            node_map: dict[str, StoredCell] = {}
            node_rows: list[sqlite3.Row] = list(cursor.fetchall())
            for row in node_rows:
                struct_cell = sqlite_cell(row, "struct_data")
                meta = json_loads(struct_cell if isinstance(struct_cell, str) else None)
                node_id = as_str(sqlite_cell(row, "id"))
                try:
                    visibility = validate_cell_visibility(as_str(sqlite_cell(row, "visibility")))
                except ValueError as error:
                    raise BrainCellDataContractError("stored Cell visibility is invalid") from error
                node_map[node_id] = StoredCell(
                    id=node_id,
                    cell_kind=as_str(sqlite_cell(row, "cell_kind")),
                    content=as_str(sqlite_cell(row, "content")),
                    source_type=as_str(sqlite_cell(row, "source_type")) or None,
                    source_ref=as_str(sqlite_cell(row, "source_ref")) or None,
                    title=as_str(sqlite_cell(row, "title")) or None,
                    metadata=meta if is_json_dict(meta) else {},
                    scope_path=as_str(sqlite_cell(row, "scope_path")) or None,
                    content_hash=as_str(sqlite_cell(row, "content_hash")) or None,
                    confidence=as_float(sqlite_cell(row, "confidence"), default=0.5),
                    visibility=visibility,
                    tenant_id=as_str(sqlite_cell(row, "tenant_id")) or None,
                    user_id=as_str(sqlite_cell(row, "user_id")) or None,
                )

        return [
            CellSearchResult(
                node=node_map[rid],
                score=score,
                vector_score=vec_hits.get(rid),
                text_score=text_hits.get(rid),
            )
            for rid, score in ranked
            if rid in node_map
        ]


__all__ = ["SearchMixin"]

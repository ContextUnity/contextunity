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

from .codecs import json_loads, sqlite_cell, vec_to_bytes
from .connection import SqliteConnectionMixin

logger = get_contextunit_logger(__name__)

# sqlite-vec's KNN MATCH query has a hard maximum K of 4096. This limits one
# nearest-neighbour query, not the number of vectors stored in the database.
_SQLITE_VEC_MAX_K = 4096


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
        - Vector search via sqlite-vec ``vec_distance_L2``
        - Text search via SQLite ``LIKE`` (no tsvector/trigrams)
        - Results fused using weighted sum or RRF
        """
        if not tenant_id or candidate_k <= 0 or limit <= 0:
            return []

        vec_hits: dict[str, float] = {}
        text_hits: dict[str, float] = {}

        with self._get_connection(load_vector=bool(query_vec)) as db:
            # Vector search (if sqlite-vec available)
            if self.has_sqlite_vec() and query_vec:
                count_cursor = db.execute("SELECT COUNT(*) AS total FROM vec_cells")
                count_rows: list[sqlite3.Row] = list(count_cursor.fetchall())
                total_cell = sqlite_cell(count_rows[0], "total") if count_rows else 0
                total_vectors = total_cell if isinstance(total_cell, int) else 0
                max_candidate_window = min(total_vectors, _SQLITE_VEC_MAX_K)
                candidate_window = min(candidate_k, max_candidate_window)

                while candidate_window > 0:
                    cursor = db.execute(
                        """
                        SELECT node_id, distance
                        FROM vec_cells
                        WHERE embedding MATCH ?
                        ORDER BY distance
                        LIMIT ?
                        """,
                        [vec_to_bytes(query_vec), candidate_window],
                    )
                    vec_rows: list[sqlite3.Row] = list(cursor.fetchall())
                    candidate_hits: dict[str, float] = {}
                    for row in vec_rows:
                        node_id = as_str(sqlite_cell(row, "node_id"))
                        dist_cell = sqlite_cell(row, "distance")
                        dist = float(dist_cell) if isinstance(dist_cell, (int, float)) else 0.0
                        candidate_hits[node_id] = 1.0 / (1.0 + dist)

                    node_placeholders = ", ".join("?" for _ in candidate_hits)
                    filter_q = f"""
                        SELECT id FROM cells
                        WHERE tenant_id = ? AND id IN ({node_placeholders})
                    """
                    filter_params: list[object] = [tenant_id, *candidate_hits.keys()]

                    visibility_q, visibility_params = _visibility_filter(user_id)
                    filter_q += visibility_q
                    filter_params.extend(visibility_params)
                    filter_q += f" AND {CELL_CURRENTNESS_SQL}"
                    if cell_kinds:
                        kind_placeholders = ", ".join("?" for _ in cell_kinds)
                        filter_q += f" AND cell_kind IN ({kind_placeholders})"
                        filter_params.extend(cell_kinds)
                    if source_types:
                        st_ph = ", ".join("?" for _ in source_types)
                        filter_q += f" AND source_type IN ({st_ph})"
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
                        filter_q += (
                            " AND json_extract(struct_data, '$.source_key') LIKE ? ESCAPE '\\'"
                        )
                        escaped = (
                            source_key_prefix.replace("\\", "\\\\")
                            .replace("%", "\\%")
                            .replace("_", "\\_")
                        )
                        filter_params.append(f"{escaped}%")

                    cursor = db.execute(filter_q, filter_params)
                    filter_rows: list[sqlite3.Row] = list(cursor.fetchall())
                    valid_ids = {as_str(sqlite_cell(row, "id")) for row in filter_rows}
                    vec_hits = {
                        node_id: score
                        for node_id, score in candidate_hits.items()
                        if node_id in valid_ids
                    }
                    if len(vec_hits) >= candidate_k or candidate_window >= max_candidate_window:
                        break
                    candidate_window = min(
                        max_candidate_window,
                        max(candidate_window + 1, candidate_window * 2),
                    )

            # Text search (LIKE fallback)
            if query_text and query_text.strip():
                text_q = """
                    SELECT id FROM cells
                    WHERE tenant_id = ?
                      AND (content LIKE ? OR keywords_text LIKE ? OR title LIKE ?)
                """
                like_pat = f"%{query_text.strip()}%"
                text_params: list[object] = [tenant_id, like_pat, like_pat, like_pat]

                visibility_q, visibility_params = _visibility_filter(user_id)
                text_q += visibility_q
                text_params.extend(visibility_params)
                text_q += f" AND {CELL_CURRENTNESS_SQL}"
                if cell_kinds:
                    kind_placeholders = ", ".join("?" for _ in cell_kinds)
                    text_q += f" AND cell_kind IN ({kind_placeholders})"
                    text_params.extend(cell_kinds)
                if source_types:
                    source_placeholders = ", ".join("?" for _ in source_types)
                    text_q += f" AND source_type IN ({source_placeholders})"
                    text_params.extend(source_types)
                if scope:
                    scope_q, scope_params = _scope_filter(
                        scope, scope_match=scope_match, max_depth=max_depth
                    )
                    text_q += scope_q
                    text_params.extend(scope_params)
                for key, value in sorted((metadata_filter or {}).items()):
                    text_q += " AND json_extract(struct_data, ?) = ?"
                    text_params.extend([f"$.{key}", value])
                if source_key_prefix:
                    text_q += " AND json_extract(struct_data, '$.source_key') LIKE ? ESCAPE '\\'"
                    escaped = (
                        source_key_prefix.replace("\\", "\\\\")
                        .replace("%", "\\%")
                        .replace("_", "\\_")
                    )
                    text_params.append(f"{escaped}%")

                text_q += """
                    ORDER BY
                        CASE
                            WHEN lower(COALESCE(title, '')) = lower(?) THEN 0
                            WHEN lower(COALESCE(title, '')) LIKE lower(?) THEN 1
                            WHEN lower(COALESCE(keywords_text, '')) LIKE lower(?) THEN 2
                            ELSE 3
                        END,
                        id
                    LIMIT ?
                """
                text_params.extend([query_text.strip(), like_pat, like_pat, candidate_k])

                cursor = db.execute(text_q, text_params)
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

            ranked = sorted(scored, key=lambda x: x[1], reverse=True)[:limit]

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

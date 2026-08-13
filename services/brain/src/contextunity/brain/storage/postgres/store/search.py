"""Hybrid search operations."""

from __future__ import annotations

from abc import ABC
from collections.abc import Iterable
from typing import override

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import StorageError
from contextunity.core.narrowing import as_float, as_str
from contextunity.core.search_cells import validate_cell_visibility
from contextunity.core.types import is_json_dict
from psycopg import errors as pg_errors
from psycopg import sql
from psycopg.rows import dict_row

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ..models import CellSearchResult, PathMatch, ScopePath, StoredCell
from .base import PostgresStoreBase
from .helpers import PgConnection, vec

logger = get_contextunit_logger(__name__)


class SearchMixin(PostgresStoreBase, ABC):
    """Mixin for hybrid vector + text search."""

    @override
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
        **kwargs: object,
    ) -> list[CellSearchResult]:
        """Hybrid vector + text search with configurable fusion."""
        _ = kwargs
        if not tenant_id or candidate_k <= 0 or limit <= 0:
            return []

        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            where, params = self._build_scope_filters(
                tenant_id=tenant_id,
                user_id=user_id,
                scope=scope,
                scope_match=scope_match,
                max_depth=max_depth,
                cell_kinds=cell_kinds,
                source_types=source_types,
                metadata_filter=metadata_filter,
                source_key_prefix=source_key_prefix,
                current_only=current_only,
            )
            where_sql = sql.SQL(" AND ").join(where)

            vector_hits: dict[str, float] = {}
            if query_vec and vector_weight > 0:
                vec_query = (
                    sql.SQL(
                        (
                            "SELECT id, GREATEST(0.0, 1 - (embedding <=> %s::vector)) "
                            "AS score FROM cells WHERE embedding IS NOT NULL AND "
                        )
                    )
                    + where_sql
                    + sql.SQL(" ORDER BY embedding <=> %s::vector LIMIT %s")
                )
                vector_hits = await self._fetch_scores(
                    conn,
                    vec_query,
                    [vec(query_vec), *params, vec(query_vec), candidate_k],
                    "score",
                )

            # Text search
            text_hits = {}
            if query_text.strip():
                text_query = (
                    sql.SQL(
                        (
                            "SELECT id, ts_rank_cd("
                            "search_vector || COALESCE(keywords_vector, ''::tsvector),"
                            "websearch_to_tsquery('simple', %s)"
                            ") AS score FROM cells"
                            " WHERE ("
                            "search_vector || COALESCE(keywords_vector, ''::tsvector)"
                            ") @@ websearch_to_tsquery('simple', %s) AND "
                        )
                    )
                    + where_sql
                    + sql.SQL(" ORDER BY score DESC LIMIT %s")
                )

                text_hits = await self._fetch_scores(
                    conn, text_query, [query_text, query_text, *params, candidate_k], "score"
                )

            # Fuse results
            ranked = self._fuse_results(
                vector_hits, text_hits, fusion, rrf_k, vector_weight, text_weight, limit
            )

            if not ranked:
                return []

            nodes = await self._fetch_nodes(conn, tenant_id, [r[0] for r in ranked])
            node_map = {n.id: n for n in nodes}

            return [
                CellSearchResult(
                    node=node_map[rid],
                    score=score,
                    vector_score=vector_hits.get(rid),
                    text_score=text_hits.get(rid),
                )
                for rid, score in ranked
                if rid in node_map
            ]

    def _build_scope_filters(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        scope: ScopePath | None,
        scope_match: PathMatch,
        max_depth: int | None,
        cell_kinds: list[str] | None = None,
        source_types: list[str] | None = None,
        metadata_filter: dict[str, str] | None = None,
        source_key_prefix: str | None = None,
        current_only: bool = False,
    ) -> tuple[list[sql.SQL], list[object]]:
        """Build WHERE clause filters."""
        where = [sql.SQL("tenant_id = %s")]
        params: list[object] = [tenant_id]
        where.append(sql.SQL(CELL_CURRENTNESS_SQL))
        if user_id:
            where.append(
                sql.SQL(
                    "(visibility IN ('tenant', 'public') "
                    "OR (visibility = 'private' AND user_id = %s))"
                )
            )
            params.append(user_id)
        else:
            where.append(sql.SQL("visibility <> 'private'"))
        if scope:
            if scope_match == "exact":
                where.append(sql.SQL("scope_path = %s::ltree"))
                params.append(scope.path)
            elif scope_match == "descendants":
                where.append(sql.SQL("scope_path <@ %s::ltree"))
                params.append(scope.path)
                if max_depth is not None:
                    where.append(sql.SQL("nlevel(scope_path) - nlevel(%s::ltree) <= %s"))
                    params.extend([scope.path, max_depth])
            else:
                raise ValueError(f"unknown scope_match: {scope_match}")
        if cell_kinds:
            where.append(sql.SQL("cell_kind = ANY(%s::text[])"))
            params.append(cell_kinds)
        if source_types:
            where.append(sql.SQL("source_type = ANY(%s::text[])"))
            params.append(source_types)
        for key, value in sorted((metadata_filter or {}).items()):
            where.append(sql.SQL("struct_data ->> %s = %s"))
            params.extend([key, value])
        if source_key_prefix:
            where.append(sql.SQL("struct_data ->> 'source_key' LIKE %s ESCAPE '\\'"))
            escaped = (
                source_key_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            )
            params.append(f"{escaped}%")
        return where, params

    async def _fetch_scores(
        self, conn: PgConnection, query: sql.Composed, params: list[object], key: str
    ) -> dict[str, float]:
        """Execute query and extract scores."""
        try:
            cur = conn.cursor(row_factory=dict_row)
            rows = await cur.execute(query, params)
        except pg_errors.UndefinedColumn as e:
            raise StorageError(f"Schema mismatch: {e}", code="SCHEMA_MISMATCH") from e
        except pg_errors.DatabaseError as e:
            raise StorageError(f"Query failed: {e}", code="DB_QUERY_ERROR") from e

        scores: dict[str, float] = {}
        async for raw_row in rows:
            if not is_json_dict(raw_row):
                continue
            score_cell = raw_row.get(key)
            if score_cell is None:
                continue
            scores[as_str(raw_row.get("id"))] = max(0.0, as_float(score_cell))
        return scores

    async def _fetch_nodes(
        self, conn: PgConnection, tenant_id: str, ids: Iterable[str]
    ) -> list[StoredCell]:
        """Fetch full node data."""
        cur = conn.cursor(row_factory=dict_row)
        rows = await cur.execute(
            f"""
            SELECT id, cell_kind, source_type, source_ref, title, content,
                   struct_data, scope_path, content_hash, confidence, visibility,
                   tenant_id, user_id
            FROM cells WHERE tenant_id = %s AND id = ANY(%s::text[])
              AND {CELL_CURRENTNESS_SQL}
        """,
            [tenant_id, list(ids)],
        )

        nodes: list[StoredCell] = []
        async for raw_row in rows:
            if not is_json_dict(raw_row):
                continue
            struct_data = raw_row.get("struct_data")
            metadata = struct_data if is_json_dict(struct_data) else {}
            try:
                visibility = validate_cell_visibility(as_str(raw_row.get("visibility")))
            except ValueError as error:
                raise BrainCellDataContractError("stored Cell visibility is invalid") from error
            nodes.append(
                StoredCell(
                    id=as_str(raw_row.get("id")),
                    cell_kind=as_str(raw_row.get("cell_kind")),
                    content=as_str(raw_row.get("content")),
                    source_type=as_str(raw_row.get("source_type")) or None,
                    source_ref=as_str(raw_row.get("source_ref")) or None,
                    title=as_str(raw_row.get("title")) or None,
                    metadata=metadata,
                    scope_path=as_str(raw_row.get("scope_path")) or None,
                    content_hash=as_str(raw_row.get("content_hash")) or None,
                    confidence=as_float(raw_row.get("confidence"), default=0.5),
                    visibility=visibility,
                    tenant_id=as_str(raw_row.get("tenant_id")) or None,
                    user_id=as_str(raw_row.get("user_id")) or None,
                )
            )
        return nodes

    def _fuse_results(
        self,
        vec_hits: dict[str, float],
        txt_hits: dict[str, float],
        fusion: str,
        rrf_k: int,
        vec_w: float,
        txt_w: float,
        limit: int,
    ) -> list[tuple[str, float]]:
        """Fuse vector and text search results."""
        ids = set(vec_hits) | set(txt_hits)
        if not ids:
            return []

        if fusion == "rrf":
            vec_rank = {rid: rank for rank, rid in enumerate(vec_hits.keys(), 1)}
            txt_rank = {rid: rank for rank, rid in enumerate(txt_hits.keys(), 1)}
            scored = [
                (rid, sum(1.0 / (rrf_k + r.get(rid, rrf_k * 10)) for r in [vec_rank, txt_rank]))
                for rid in ids
            ]
        else:
            scored = [
                (
                    rid,
                    max(0.0, vec_w * vec_hits.get(rid, 0.0) + txt_w * txt_hits.get(rid, 0.0)),
                )
                for rid in ids
            ]

        return sorted(scored, key=lambda x: x[1], reverse=True)[:limit]

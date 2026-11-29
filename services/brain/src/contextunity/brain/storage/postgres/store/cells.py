"""Canonical BrainCell persistence and direct reads for PostgreSQL."""

from __future__ import annotations

from abc import ABC
from collections.abc import Sequence

from contextunity.core.cell_source import CellSourceSubject
from contextunity.core.search_cells import CellKind, CellVisibility, SearchScope
from contextunity.core.types import JsonDict
from psycopg.errors import InsufficientPrivilege, UniqueViolation

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage._cell_upsert import prepare_cell_upserts
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL
from contextunity.brain.storage.protocols.cells import CellUpsertInput

from ._cell_edges_common import scope_allows
from .base import PostgresStoreBase
from .helpers import Json, fetch_all, set_tenant_context


def _visibility_filter(user_id: str | None) -> tuple[str, dict[str, object]]:
    if user_id is None:
        return "visibility <> 'private'", {}
    return (
        "(user_id = %(user_id)s OR visibility IN ('tenant', 'public'))",
        {"user_id": user_id},
    )


class CellsMixin(PostgresStoreBase, ABC):
    """PostgreSQL implementation of canonical BrainCell operations."""

    async def upsert_cell(
        self,
        *,
        tenant_id: str,
        cell_kind: CellKind,
        content: str,
        metadata: JsonDict | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str | None = None,
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: CellVisibility = "tenant",
    ) -> JsonDict:
        """Upsert BrainCell with content-hash idempotency."""
        rows = await self.upsert_cells(
            tenant_id=tenant_id,
            cells=(
                CellUpsertInput(
                    cell_kind=cell_kind,
                    content=content,
                    metadata=metadata,
                    cell_id=cell_id,
                    user_id=user_id,
                    scope_path=scope_path,
                    content_hash=content_hash,
                    source_type=source_type,
                    source_ref=source_ref,
                    confidence=confidence,
                    visibility=visibility,
                ),
            ),
        )
        return rows[0]

    async def upsert_cells(
        self,
        *,
        tenant_id: str,
        cells: Sequence[CellUpsertInput],
    ) -> list[JsonDict]:
        """Atomically upsert validated Cells through one tenant RLS transaction."""
        prepared_cells = prepare_cell_upserts(tenant_id=tenant_id, cells=cells)
        if not prepared_cells:
            return []
        async with await self.tenant_connection(tenant_id) as conn:
            try:
                rows: list[JsonDict] = []
                for cell in prepared_cells:
                    await set_tenant_context(
                        conn,
                        tenant_id,
                        cell.user_id,
                        search_path=self._rls_search_path(),
                    )
                    result = await fetch_all(
                        conn,
                        """
                INSERT INTO cells (
                    id, tenant_id, user_id, cell_kind, source_type, source_ref,
                    content, struct_data, scope_path, content_hash, confidence, visibility
                ) VALUES (
                    %(id)s, %(tenant_id)s, %(user_id)s, %(cell_kind)s, %(source_type)s,
                    %(source_ref)s,
                    %(content)s, %(struct_data)s, %(scope_path)s, %(content_hash)s,
                    %(confidence)s, %(visibility)s
                )
                ON CONFLICT (id) DO UPDATE SET
                    content = excluded.content,
                    struct_data = excluded.struct_data,
                    scope_path = excluded.scope_path,
                    content_hash = excluded.content_hash,
                    source_ref = excluded.source_ref,
                    source_type = excluded.source_type,
                    confidence = excluded.confidence,
                    visibility = excluded.visibility,
                    updated_at = now()
                WHERE cells.tenant_id = excluded.tenant_id
                  AND cells.user_id IS NOT DISTINCT FROM excluded.user_id
                  AND cells.source_revision_id IS NULL
                RETURNING id, tenant_id, cell_kind, source_type,
                          scope_path, content_hash, confidence, visibility, created_at, updated_at
                """,
                        {
                            "id": cell.cell_id,
                            "tenant_id": tenant_id,
                            "user_id": cell.user_id,
                            "cell_kind": cell.cell_kind,
                            "source_type": cell.source_type,
                            "source_ref": cell.source_ref,
                            "content": cell.content,
                            "struct_data": Json(cell.metadata),
                            "scope_path": cell.scope_path,
                            "content_hash": cell.content_hash,
                            "confidence": cell.confidence,
                            "visibility": cell.visibility,
                        },
                    )
                    if not result:
                        raise BrainCellDataContractError(
                            "Cell identity crosses its tenant or owner authority boundary"
                        )
                    rows.append(result[0])
            except (InsufficientPrivilege, UniqueViolation) as exc:
                raise BrainCellDataContractError(
                    "Cell identity crosses its tenant or owner authority boundary"
                ) from exc
            return rows

    async def query_cells(
        self,
        *,
        tenant_id: str,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        offset: int = 0,
        user_id: str | None = None,
        subject: CellSourceSubject | None = None,
    ) -> list[JsonDict]:
        """Query canonical Cells with explicit public visibility parity."""
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            where_clauses = ["tenant_id = %(tenant_id)s"]
            params: dict[str, object] = {
                "tenant_id": tenant_id,
                "limit": limit,
                "offset": offset,
            }
            if subject is not None:
                if subject.tenant_id != tenant_id:
                    raise ValueError("query subject tenant_id must match tenant_id")
                where_clauses.append("user_id IS NOT DISTINCT FROM %(subject_user_id)s")
                params["subject_user_id"] = subject.user_id
            visibility_sql, visibility_params = _visibility_filter(user_id)
            where_clauses.append(visibility_sql)
            where_clauses.append(CELL_CURRENTNESS_SQL)
            params.update(visibility_params)
            if cell_kind:
                where_clauses.append("cell_kind = %(cell_kind)s")
                params["cell_kind"] = cell_kind
            if source_type:
                where_clauses.append("source_type = %(source_type)s")
                params["source_type"] = source_type
            if scope_path:
                where_clauses.append("scope_path = %(scope_path)s")
                params["scope_path"] = scope_path
            if query_text:
                where_clauses.append("search_vector @@ plainto_tsquery('simple', %(query_text)s)")
                params["query_text"] = query_text
            if metadata_filter:
                where_clauses.append("struct_data @> %(metadata_filter)s::jsonb")
                params["metadata_filter"] = Json(metadata_filter)
            order_by = (
                "CAST(struct_data ->> 'source_record_ordinal' AS INTEGER), id"
                if metadata_filter and isinstance(metadata_filter.get("source_key"), str)
                else "created_at DESC, id"
            )
            sql = f"""
                SELECT id, tenant_id, cell_kind, content, struct_data as metadata,
                       content_hash, scope_path, source_type, source_ref,
                       confidence, visibility
                FROM cells
                WHERE {" AND ".join(where_clauses)}
                ORDER BY {order_by}
                LIMIT %(limit)s
                OFFSET %(offset)s
            """
            return await fetch_all(conn, sql, params)

    async def get_cell(
        self,
        *,
        tenant_id: str,
        cell_id: str,
        user_id: str | None = None,
        project_id: str | None = None,
        scope: SearchScope | None = None,
    ) -> JsonDict | None:
        if project_id == "":
            return None
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            visibility_sql, visibility_params = _visibility_filter(user_id)
            params: dict[str, object] = {
                "tenant_id": tenant_id,
                "cell_id": cell_id,
                **visibility_params,
            }
            rows = await fetch_all(
                conn,
                f"""
                SELECT id, tenant_id, cell_kind, content, struct_data as metadata,
                       content_hash, source_type, source_ref,
                       scope_path, confidence, visibility, created_at, updated_at
                FROM cells
                WHERE tenant_id = %(tenant_id)s
                  AND id = %(cell_id)s
                  AND {visibility_sql}
                  AND {CELL_CURRENTNESS_SQL}
                """,
                params,
            )
            if not rows:
                return None
            result = rows[0]
            if scope is not None and not scope_allows(scope, result.get("scope_path")):
                return None
            return result


__all__ = ["CellsMixin"]

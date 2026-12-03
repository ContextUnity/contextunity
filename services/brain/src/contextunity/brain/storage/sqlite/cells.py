"""Canonical BrainCell persistence and direct reads for SQLite."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from contextunity.core.cell_source import CellSourceSubject
from contextunity.core.search_cells import CellKind, CellVisibility, SearchScope
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage._cell_upsert import prepare_cell_upserts
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL
from contextunity.brain.storage.protocols.cells import CellUpsertInput

from ._cell_edges_common import scope_allows
from .codecs import token_match_sql
from .connection import SqliteConnectionMixin


def _visibility_clause(user_id: str | None) -> tuple[str, tuple[object, ...]]:
    if user_id is None:
        return "visibility <> 'private'", ()
    return "(user_id = ? OR visibility IN ('tenant', 'public'))", (user_id,)


def _decode_metadata(row: sqlite3.Row) -> JsonDict:
    data = dict(row)
    metadata = data.get("metadata")
    if isinstance(metadata, str):
        try:
            data["metadata"] = json.loads(metadata)
        except (json.JSONDecodeError, TypeError):
            data["metadata"] = {}
    return JsonDict(data)


class CellsMixin(SqliteConnectionMixin):
    """SQLite implementation of canonical BrainCell operations."""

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
        """Upsert a Cell without crossing its immutable tenant/owner boundary."""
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
        """Atomically upsert validated Cells without crossing authority boundaries."""
        prepared_cells = prepare_cell_upserts(tenant_id=tenant_id, cells=cells)
        if not prepared_cells:
            return []
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            rows: list[JsonDict] = []
            for cell in prepared_cells:
                cur.execute(
                    """
                INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type,
                                   source_ref, content, struct_data, scope_path, content_hash,
                                   confidence, visibility, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT (id) DO UPDATE SET
                    content = excluded.content,
                    struct_data = excluded.struct_data,
                    scope_path = excluded.scope_path,
                    content_hash = excluded.content_hash,
                    source_ref = excluded.source_ref,
                    source_type = excluded.source_type,
                    confidence = excluded.confidence,
                    visibility = excluded.visibility,
                    updated_at = datetime('now')
                WHERE cells.tenant_id = excluded.tenant_id
                  AND cells.user_id IS excluded.user_id
                  AND cells.source_revision_id IS NULL
                RETURNING id, tenant_id, cell_kind, source_type,
                          scope_path, content_hash, confidence, visibility, created_at, updated_at
                """,
                    (
                        cell.cell_id,
                        tenant_id,
                        cell.user_id,
                        cell.cell_kind,
                        cell.source_type,
                        cell.source_ref,
                        cell.content,
                        json.dumps(cell.metadata),
                        cell.scope_path,
                        cell.content_hash,
                        cell.confidence,
                        cell.visibility,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise BrainCellDataContractError(
                        "Cell identity conflicts with an existing authority boundary"
                    )
                rows.append(JsonDict(dict(row)))
            conn.commit()
            return rows
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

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
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            sql = """
                SELECT id, tenant_id, cell_kind, content, struct_data as metadata,
                       content_hash, scope_path, source_type, source_ref,
                       confidence, visibility
                FROM cells WHERE tenant_id = ?
            """
            params: list[object] = [tenant_id]
            if subject is not None:
                if subject.tenant_id != tenant_id:
                    raise ValueError("query subject tenant_id must match tenant_id")
                sql += " AND user_id IS ?"
                params.append(subject.user_id)
            visibility_sql, visibility_params = _visibility_clause(user_id)
            sql += f" AND {visibility_sql}"
            sql += f" AND {CELL_CURRENTNESS_SQL}"
            params.extend(visibility_params)
            if cell_kind:
                sql += " AND cell_kind = ?"
                params.append(cell_kind)
            if source_type:
                sql += " AND source_type = ?"
                params.append(source_type)
            if scope_path:
                sql += " AND scope_path = ?"
                params.append(scope_path)
            if query_text:
                token_sql, token_params = token_match_sql(query_text, ("content",))
                sql += token_sql
                params.extend(token_params)
            if metadata_filter:
                for key, value in metadata_filter.items():
                    sql += " AND json_extract(struct_data, ?) = json_extract(?, '$')"
                    params.extend((f'$."{key}"', json.dumps(value)))
            if metadata_filter and isinstance(metadata_filter.get("source_key"), str):
                sql += (
                    " ORDER BY CAST(json_extract(struct_data, '$.source_record_ordinal') "
                    "AS INTEGER), id"
                )
            else:
                sql += " ORDER BY created_at DESC, id"
            sql += " LIMIT ? OFFSET ?"
            params.extend((limit, offset))
            cur.execute(sql, params)
            return [_decode_metadata(row) for row in cur.fetchall()]
        finally:
            conn.close()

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
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            sql = """
                SELECT id, tenant_id, cell_kind, content, struct_data as metadata,
                       content_hash, source_type, source_ref,
                       scope_path, confidence, visibility, created_at, updated_at
                FROM cells WHERE tenant_id = ? AND id = ?
            """
            params: list[object] = [tenant_id, cell_id]
            visibility_sql, visibility_params = _visibility_clause(user_id)
            sql += f" AND {visibility_sql}"
            sql += f" AND {CELL_CURRENTNESS_SQL}"
            params.extend(visibility_params)
            cur.execute(sql, params)
            row = cur.fetchone()
            if row is None:
                return None
            result = _decode_metadata(row)
            scope_path = result.get("scope_path")
            if scope is not None and not scope_allows(
                scope, scope_path if isinstance(scope_path, str) else None
            ):
                return None
            return result
        finally:
            conn.close()


__all__ = ["CellsMixin"]

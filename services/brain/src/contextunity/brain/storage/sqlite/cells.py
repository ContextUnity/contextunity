"""Canonical BrainCell persistence and direct reads for SQLite."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence

from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.search_cells import (
    CellKind,
    CellVisibility,
    validate_cell_kind,
    validate_cell_visibility,
    validate_source_type,
)
from contextunity.core.types import JsonDict

from contextunity.brain.cell_confidence import cap_confidence
from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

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
        cell_kind = validate_cell_kind(cell_kind)
        visibility = validate_cell_visibility(visibility)
        persisted_source_type = validate_source_type(source_type or "manual")
        try:
            canonical_hash = canonical_braincell_content_hash(
                identity=braincell_identity_input(
                    source_type=source_type,
                    metadata=metadata,
                ),
                tenant_id=tenant_id,
                user_id=user_id,
                cell_kind=cell_kind,
                content=content,
            )
        except ValueError as exc:
            raise BrainCellDataContractError(
                "BrainCell identity input violates canonical source policy"
            ) from exc
        if content_hash is not None and content_hash != canonical_hash:
            raise BrainCellDataContractError(
                "Caller-supplied BrainCell content_hash does not match canonical identity"
            )
        content_hash = canonical_hash
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            capped = cap_confidence(persisted_source_type, confidence)
            meta = dict(metadata or {})
            meta.update(
                {
                    "cell_kind": cell_kind,
                    "confidence": capped,
                    "visibility": visibility,
                }
            )
            if source_ref is not None:
                meta["source_ref"] = source_ref
            if cell_id is None:
                cell_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}:{content_hash}"))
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
                    cell_id,
                    tenant_id,
                    user_id,
                    cell_kind,
                    persisted_source_type,
                    source_ref,
                    content,
                    json.dumps(meta),
                    scope_path,
                    content_hash,
                    capped,
                    visibility,
                ),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                raise BrainCellDataContractError(
                    "Cell identity conflicts with an existing authority boundary"
                )
            conn.commit()
            return JsonDict(dict(row))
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
                sql += " AND content LIKE ?"
                params.append(f"%{query_text}%")
            if metadata_filter:
                for key, value in metadata_filter.items():
                    sql += " AND json_extract(struct_data, ?) = json_extract(?, '$')"
                    params.extend((f'$."{key}"', json.dumps(value)))
            sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend((limit, offset))
            cur.execute(sql, params)
            return [_decode_metadata(row) for row in cur.fetchall()]
        finally:
            conn.close()

    async def get_cell(
        self, *, tenant_id: str, cell_id: str, user_id: str | None = None
    ) -> JsonDict | None:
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
            return None if row is None else _decode_metadata(row)
        finally:
            conn.close()

    async def delete_documentation_cells(
        self,
        *,
        tenant_id: str,
        targets: Sequence[tuple[str, str]],
    ) -> JsonDict:
        """Delete only unmanaged documentation chunks or preserve every chunk."""
        expected = dict(targets)
        if not expected or len(expected) != len(targets):
            return JsonDict(
                {"status": "conflict", "deleted_count": 0, "expected_count": len(targets)}
            )
        conn = self._get_connection()
        cur = conn.cursor()
        placeholders = ", ".join("?" for _ in expected)
        try:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute(
                f"""SELECT id, content_hash FROM cells
                WHERE tenant_id = ? AND source_type = 'documentation'
                  AND cell_kind = 'documentation' AND source_id IS NULL
                  AND id IN ({placeholders})""",
                [tenant_id, *expected],
            )
            rows = {str(row["id"]): str(row["content_hash"]) for row in cur.fetchall()}
            if len(rows) != len(expected) or any(
                rows.get(cell_id) != content_hash for cell_id, content_hash in expected.items()
            ):
                conn.rollback()
                return JsonDict(
                    {
                        "status": "conflict",
                        "deleted_count": 0,
                        "expected_count": len(expected),
                    }
                )
            cur.execute(
                f"""DELETE FROM cells
                WHERE tenant_id = ? AND source_type = 'documentation'
                  AND cell_kind = 'documentation' AND source_id IS NULL
                  AND id IN ({placeholders})""",
                [tenant_id, *expected],
            )
            if cur.rowcount != len(expected):
                conn.rollback()
                return JsonDict(
                    {
                        "status": "conflict",
                        "deleted_count": 0,
                        "expected_count": len(expected),
                    }
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return JsonDict(
            {"status": "deleted", "deleted_count": len(expected), "expected_count": len(expected)}
        )


__all__ = ["CellsMixin"]

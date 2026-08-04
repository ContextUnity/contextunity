"""Canonical BrainCell persistence and direct reads for PostgreSQL."""

from __future__ import annotations

import uuid
from abc import ABC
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
from psycopg.errors import InsufficientPrivilege, UniqueViolation

from contextunity.brain.cell_confidence import cap_confidence
from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from .base import PostgresStoreBase
from .helpers import Json, fetch_all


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
        if cell_id is None:
            cell_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}:{content_hash}"))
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
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            try:
                rows = await fetch_all(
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
                        "id": cell_id,
                        "tenant_id": tenant_id,
                        "user_id": user_id,
                        "cell_kind": cell_kind,
                        "source_type": persisted_source_type,
                        "source_ref": source_ref,
                        "content": content,
                        "struct_data": Json(meta),
                        "scope_path": scope_path,
                        "content_hash": content_hash,
                        "confidence": capped,
                        "visibility": visibility,
                    },
                )
            except (InsufficientPrivilege, UniqueViolation) as exc:
                raise BrainCellDataContractError(
                    "Cell identity crosses its tenant or owner authority boundary"
                ) from exc
            if rows:
                return rows[0]
            raise BrainCellDataContractError(
                "Cell identity crosses its tenant or owner authority boundary"
            )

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
        """Query canonical Cells with explicit public visibility parity."""
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            where_clauses = ["tenant_id = %(tenant_id)s"]
            params: dict[str, object] = {
                "tenant_id": tenant_id,
                "limit": limit,
                "offset": offset,
            }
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
            sql = f"""
                SELECT id, tenant_id, cell_kind, content, struct_data as metadata,
                       content_hash, scope_path, source_type, source_ref,
                       confidence, visibility
                FROM cells
                WHERE {" AND ".join(where_clauses)}
                ORDER BY created_at DESC
                LIMIT %(limit)s
                OFFSET %(offset)s
            """
            return await fetch_all(conn, sql, params)

    async def get_cell(
        self, *, tenant_id: str, cell_id: str, user_id: str | None = None
    ) -> JsonDict | None:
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
            return rows[0] if rows else None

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
        params: dict[str, object] = {
            "tenant_id": tenant_id,
            "cell_ids": list(expected),
        }
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                """
                SELECT id, content_hash FROM cells
                WHERE tenant_id = %(tenant_id)s
                  AND source_type = 'documentation'
                  AND cell_kind = 'documentation'
                  AND source_id IS NULL
                  AND id = ANY(%(cell_ids)s)
                FOR UPDATE
                """,
                params,
            )
            actual = {str(row["id"]): str(row["content_hash"]) for row in rows}
            if len(actual) != len(expected) or any(
                actual.get(cell_id) != content_hash for cell_id, content_hash in expected.items()
            ):
                return JsonDict(
                    {
                        "status": "conflict",
                        "deleted_count": 0,
                        "expected_count": len(expected),
                    }
                )
            result = await conn.execute(
                """
                DELETE FROM cells
                WHERE tenant_id = %(tenant_id)s
                  AND source_type = 'documentation'
                  AND cell_kind = 'documentation'
                  AND source_id IS NULL
                  AND id = ANY(%(cell_ids)s)
                """,
                params,
            )
            if result.rowcount != len(expected):
                raise RuntimeError("documentation cell deletion lost its locked target set")
        return JsonDict(
            {"status": "deleted", "deleted_count": len(expected), "expected_count": len(expected)}
        )


__all__ = ["CellsMixin"]

"""Shared PostgreSQL source-lifecycle transaction helpers."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from hashlib import sha256
from typing import Protocol

from contextunity.core.cell_source import CELL_SOURCE_RESULT_SCHEMA, CellSourceResult
from contextunity.core.parsing import json_dumps
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import SourceOperationConflictError
from contextunity.brain.graph_enrichment import GraphEnrichmentRequest

from .base import PostgresStoreBase
from .helpers import PgConnection, execute, fetch_all

type ManifestRow = tuple[int, str, str, str, str | None, str | None, str | None, bytes | None]


def manifest_hash(rows: list[ManifestRow]) -> str:
    payload = [
        {
            "ordinal": ordinal,
            "record_key": record_key,
            "cell_id": cell_id,
            "content_hash": digest,
            "reference_label": label,
            "reference_locator": locator,
            "reference_anchor": anchor,
            "adapter_detail_hex": detail.hex() if detail is not None else None,
        }
        for ordinal, record_key, cell_id, digest, label, locator, anchor, detail in rows
    ]
    return (
        "sha256:"
        + sha256(
            json_dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
    )


async def lock_source_lifecycle(conn: PgConnection, *, tenant_id: str, source_id: str) -> None:
    """Serialize lifecycle replacement with source-backed CellEdge mutation."""
    await execute(
        conn,
        "SELECT pg_advisory_xact_lock(hashtextextended(%(lock_key)s, 0))",
        {"lock_key": f"source-lifecycle:{tenant_id}:{source_id}"},
    )


def _result_from_row(row: JsonDict, *, replayed: bool) -> CellSourceResult:
    return CellSourceResult.model_validate_json(
        json_dumps(
            {
                "schema": CELL_SOURCE_RESULT_SCHEMA,
                "outcome": row.get("applied_outcome"),
                "replayed": replayed,
                "source_id": row.get("source_id"),
                "revision_id": row.get("revision_id"),
                "previous_revision_id": row.get("previous_revision_id"),
                "state": row.get("result_state"),
                "record_count": row.get("record_count"),
                "embedding_jobs_queued": row.get("embedding_jobs_queued"),
            }
        )
    )


class SourceLifecycleOperationProtocol(Protocol):
    """Internal typed requirements shared by source-lifecycle operations."""

    async def enqueue_graph_enrichment_in_transaction(
        self,
        *,
        transaction: PgConnection,
        request: GraphEnrichmentRequest,
        retry_limit: int,
    ) -> object: ...

    def _source_lifecycle_connection(
        self, tenant_id: str, *, user_id: str | None
    ) -> AbstractAsyncContextManager[PgConnection]: ...

    @staticmethod
    async def _replay(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None: ...


class SourceLifecycleCommonMixin(PostgresStoreBase):
    """Shared PostgreSQL source-lifecycle transaction helpers."""

    @asynccontextmanager
    async def _source_lifecycle_connection(
        self, tenant_id: str, *, user_id: str | None
    ) -> AsyncGenerator[PgConnection]:
        """Use the DSN owner only for the canonical aggregate writer transaction."""
        pool = await self._get_pool()
        async with pool.connection() as conn:
            quoted_schema = '"' + self._schema.replace('"', '""') + '"'
            actual_user = user_id if user_id is not None else "*"
            _ = await conn.execute(
                """
                SELECT
                    set_config('app.current_tenant', %s, true),
                    set_config('app.current_user', %s, true),
                    set_config('search_path', %s, true)
                """,
                (tenant_id, actual_user, f"{quoted_schema}, public"),
            )
            try:
                yield conn
                if not conn.closed:
                    await conn.commit()
            except Exception:
                if not conn.closed:
                    await conn.rollback()
                raise

    @staticmethod
    async def _replay(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None:
        rows = await fetch_all(
            conn,
            """
            SELECT revision.revision_id, revision.source_id, revision.previous_revision_id,
                   revision.command_hash, revision.producer_source_type,
                   revision.applied_outcome, revision.result_state, revision.record_count,
                   revision.embedding_jobs_queued
            FROM cell_source_revisions AS revision
            JOIN cell_sources AS source
              ON source.tenant_id = revision.tenant_id
              AND source.source_id = revision.source_id
            WHERE revision.tenant_id = %(tenant_id)s
              AND revision.operation_id = %(operation_id)s
              AND source.user_id IS NOT DISTINCT FROM %(user_id)s
            """,
            {"tenant_id": tenant_id, "user_id": user_id, "operation_id": operation_id},
        )
        if not rows:
            return None
        row = rows[0]
        if (
            row.get("command_hash") != command_hash
            or row.get("producer_source_type") != producer_source_type
        ):
            raise SourceOperationConflictError()
        return _result_from_row(row, replayed=True)

    async def get_cell_source_replay(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None:
        """Read one exact durable receipt before applying mutable C0 bounds."""
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            return await self._replay(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )

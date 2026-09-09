"""Shared SQLite source-lifecycle primitives."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from hashlib import sha256
from typing import Literal

from contextunity.core.cell_source import CELL_SOURCE_RESULT_SCHEMA, CellSourceResult
from contextunity.core.parsing import json_dumps

from contextunity.brain.core.exceptions import (
    BrainGraphError,
    SourceOperationConflictError,
)
from contextunity.brain.graph_enrichment import GraphEnrichmentRequest
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from .connection import SqliteConnectionMixin

type ManifestRow = tuple[int, str, str, str, str | None, str | None, str | None, bytes | None]


def result_from_row(row: sqlite3.Row, *, replayed: bool) -> CellSourceResult:
    """Deserialize an immutable operation receipt."""
    return CellSourceResult.model_validate_json(
        json_dumps(
            {
                "schema": CELL_SOURCE_RESULT_SCHEMA,
                "outcome": row["applied_outcome"],
                "replayed": replayed,
                "source_id": row["source_id"],
                "revision_id": row["revision_id"],
                "previous_revision_id": row["parent_revision_id"],
                "state": row["result_state"],
                "record_count": row["record_count"],
                "embedding_jobs_queued": row["embedding_jobs_queued"],
            }
        )
    )


def manifest_hash(rows: list[ManifestRow]) -> str:
    """Hash the immutable manifest projection."""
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


def snapshot_required_str(value: object, *, field: str) -> str:
    if isinstance(value, str):
        return value
    raise BrainGraphError(message=f"Source snapshot has an invalid {field}")


def snapshot_redaction_status(value: object) -> Literal["not_redacted", "redacted"]:
    """Narrow the immutable source-owned redaction classification."""
    if value == "not_redacted":
        return "not_redacted"
    if value == "redacted":
        return "redacted"
    raise BrainGraphError(message="Source snapshot has an invalid redaction status")


def snapshot_optional_str(value: object, *, field: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise BrainGraphError(message=f"Source snapshot has an invalid {field}")


def snapshot_ordinal(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise BrainGraphError(message="Source snapshot has an invalid manifest ordinal")


def snapshot_visibility(value: object) -> Literal["user", "tenant"]:
    if value == "user":
        return "user"
    if value == "tenant":
        return "tenant"
    raise BrainGraphError(message="Source snapshot has an invalid visibility")


def restore_source_history_delete_guards(cursor: sqlite3.Cursor) -> None:
    """Reinstall immutable-history delete guards after an authorized purge."""
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_delete
        BEFORE DELETE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_delete
        BEFORE DELETE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END
        """
    )


class SourceLifecycleCommonMixin(SqliteConnectionMixin):
    """Connection-bound lifecycle helpers shared by operation mixins."""

    async def enqueue_graph_enrichment_in_transaction(
        self,
        *,
        transaction: sqlite3.Connection,
        request: GraphEnrichmentRequest,
        retry_limit: int,
    ) -> object: ...

    @staticmethod
    def _remove_noncurrent_source_vectors(
        cursor: sqlite3.Cursor, *, tenant_id: str, source_id: str
    ) -> None:
        if (
            cursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
            ).fetchone()
            is None
        ):
            return
        cursor.execute(
            f"""
            DELETE FROM vec_cells WHERE node_id IN (
                SELECT cells.id FROM cells
                WHERE cells.tenant_id = ? AND cells.source_id = ?
                  AND NOT {CELL_CURRENTNESS_SQL}
            )
            """,
            (tenant_id, source_id),
        )

    @staticmethod
    def _replay(
        cursor: sqlite3.Cursor,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None:
        row = cursor.execute(
            """
            SELECT revision.revision_id, revision.source_id, revision.parent_revision_id,
                   revision.command_hash, revision.producer_source_type,
                   revision.applied_outcome, revision.result_state, revision.record_count,
                   revision.embedding_jobs_queued
            FROM cell_source_revisions AS revision
            JOIN cell_sources AS source ON source.tenant_id = revision.tenant_id
              AND source.source_id = revision.source_id
            WHERE revision.tenant_id = ? AND revision.operation_id = ?
              AND source.user_id IS ?
            """,
            (tenant_id, operation_id, user_id),
        ).fetchone()
        if row is None:
            return None
        if (
            row["command_hash"] != command_hash
            or row["producer_source_type"] != producer_source_type
        ):
            raise SourceOperationConflictError()
        return result_from_row(row, replayed=True)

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
        conn = self._get_connection()
        try:
            return self._replay(
                conn.cursor(),
                tenant_id=tenant_id,
                user_id=user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
        finally:
            conn.close()

    async def current_cell_ids(self, *, tenant_id: str, cell_ids: Sequence[str]) -> frozenset[str]:
        if not cell_ids:
            return frozenset()
        placeholders = ", ".join("?" for _ in cell_ids)
        conn = self._get_connection()
        try:
            rows = conn.execute(
                f"""SELECT cells.id FROM cells WHERE cells.tenant_id = ?
                AND cells.id IN ({placeholders}) AND {CELL_CURRENTNESS_SQL}""",
                (tenant_id, *cell_ids),
            ).fetchall()
            return frozenset(str(row["id"]) for row in rows)
        finally:
            conn.close()

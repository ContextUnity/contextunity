"""Atomic canonical Cell-source aggregate persistence for SQLite."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from hashlib import sha256

from contextunity.core.cell_source import (
    CELL_SOURCE_RESULT_SCHEMA,
    CellSourceCommand,
    CellSourceResult,
    DeleteCellSourceCommand,
    cell_source_command_hash,
)
from contextunity.core.parsing import json_dumps

from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.source_lifecycle import (
    cell_kind_for_command,
    cell_visibility_for_command,
    ingestion_kind,
    record_content_hash,
    record_metadata,
    resolve_normalization_evidence,
    source_family,
    source_identity_hash,
    source_key,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL
from contextunity.brain.storage.source_purge_receipts import receipt_payloads_contain_cell_ids

from .connection import SqliteConnectionMixin

_EDGE_DEPENDENCY_CTE = """
    WITH source_cells AS (
        SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?
    ), affected_edges AS (
        SELECT edge_id
        FROM cell_edges
        WHERE tenant_id = ? AND (
            source_cell_id IN (SELECT id FROM source_cells)
            OR target_cell_id IN (SELECT id FROM source_cells)
        )
        UNION
        SELECT revision.edge_id
        FROM cell_edge_revisions AS revision
        WHERE revision.tenant_id = ? AND (
            revision.source_cell_id IN (SELECT id FROM source_cells)
            OR revision.target_cell_id IN (SELECT id FROM source_cells)
            OR EXISTS (
                SELECT 1
                FROM json_each(revision.evidence_refs) AS evidence
                WHERE json_extract(evidence.value, '$.kind') = 'brain_cell'
                  AND json_extract(evidence.value, '$.id') IN (SELECT id FROM source_cells)
            )
        )
    )
"""


def _result_from_row(row: sqlite3.Row, *, replayed: bool) -> CellSourceResult:
    return CellSourceResult.model_validate_json(
        json_dumps(
            {
                "schema": CELL_SOURCE_RESULT_SCHEMA,
                "outcome": row["applied_outcome"],
                "replayed": replayed,
                "source_id": row["source_id"],
                "revision_id": row["revision_id"],
                "previous_revision_id": row["previous_revision_id"],
                "state": row["result_state"],
                "record_count": row["record_count"],
                "embedding_jobs_queued": row["embedding_jobs_queued"],
            }
        )
    )


type ManifestRow = tuple[int, str, str, str, str | None, str | None, str | None, bytes | None]


def _manifest_hash(rows: list[ManifestRow]) -> str:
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


def _restore_source_history_delete_guards(cursor: sqlite3.Cursor) -> None:
    """Reinstall immutable-history delete guards after one authorized purge."""
    cursor.execute(
        """
        CREATE TRIGGER cell_source_revisions_no_delete
        BEFORE DELETE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER cell_source_revision_cells_no_delete
        BEFORE DELETE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END
        """
    )


class SourceLifecycleMixin(SqliteConnectionMixin):
    """SQLite implementation of source revision CAS, replay, and currentness."""

    @staticmethod
    def _remove_noncurrent_source_vectors(
        cursor: sqlite3.Cursor,
        *,
        tenant_id: str,
        source_id: str,
    ) -> None:
        """Keep the derived SQLite KNN index limited to current source Cells."""
        if (
            cursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
            ).fetchone()
            is None
        ):
            return
        cursor.execute(
            f"""
            DELETE FROM vec_cells
            WHERE node_id IN (
                SELECT cells.id
                FROM cells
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
            SELECT revision.revision_id, revision.source_id, revision.previous_revision_id,
                   revision.command_hash, revision.producer_source_type,
                   revision.applied_outcome, revision.result_state, revision.record_count,
                   revision.embedding_jobs_queued
            FROM cell_source_revisions AS revision
            JOIN cell_sources AS source
              ON source.tenant_id = revision.tenant_id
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

    async def apply_cell_source_command(
        self,
        *,
        command: CellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult:
        adapter_evidence = resolve_normalization_evidence(command)
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        identity_hash = source_identity_hash(command)
        family = source_family(command.source)
        kind = ingestion_kind(command.source)
        stable_key = source_key(command.source)
        conn = self._get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            replay = self._replay(
                cursor,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                conn.commit()
                return replay

            source = cursor.execute(
                """
                SELECT source_id, current_revision_id, revision_number, state,
                       scope_path, visibility, owner_source_type
                FROM cell_sources
                WHERE tenant_id = ? AND identity_hash = ?
                """,
                (tenant_id, identity_hash),
            ).fetchone()
            previous_revision_id: str | None = None
            if source is None:
                if command.expected_revision_id is not None or command.reactivate_deleted:
                    raise StaleSourceRevisionError()
                source_id = str(uuid.uuid4())
                revision_number = 1
                outcome = "created"
                cursor.execute(
                    """
                    INSERT INTO cell_sources (
                        source_id, tenant_id, user_id, identity_hash, source_family,
                        ingestion_kind, source_key, scope_path, visibility,
                        owner_source_type, state, current_revision_id, revision_number
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', NULL, 0)
                    """,
                    (
                        source_id,
                        tenant_id,
                        command.subject.user_id,
                        identity_hash,
                        family,
                        kind,
                        stable_key,
                        command.scope_path,
                        command.visibility,
                        producer_source_type,
                    ),
                )
            else:
                source_id = str(source["source_id"])
                previous_revision_id = str(source["current_revision_id"])
                if (
                    command.expected_revision_id is None
                    or str(command.expected_revision_id) != previous_revision_id
                ):
                    raise StaleSourceRevisionError()
                if source["owner_source_type"] != producer_source_type:
                    raise SourceLifecycleStateError(
                        message="Source producer authority does not match the aggregate owner"
                    )
                state = str(source["state"])
                if state == "purged":
                    raise SourceLifecycleStateError(message="Purged sources cannot be reactivated")
                if state == "deleted":
                    if not command.reactivate_deleted:
                        raise SourceLifecycleStateError(
                            message="Deleted sources require explicit reactivation"
                        )
                    if (
                        source["scope_path"] != command.scope_path
                        or source["visibility"] != command.visibility
                    ):
                        raise SourceLifecycleStateError(
                            message="Source reactivation cannot widen scope or visibility"
                        )
                    outcome = "reactivated"
                else:
                    if command.reactivate_deleted:
                        raise SourceLifecycleStateError(
                            message="Reactivation is valid only for a deleted source"
                        )
                    if source["visibility"] == "user" and command.visibility == "tenant":
                        raise SourceLifecycleStateError(
                            message="Active source replacement cannot widen visibility"
                        )
                    outcome = "replaced"
                revision_number = int(source["revision_number"]) + 1

            revision_id = str(uuid.uuid4())
            cell_rows: list[ManifestRow] = []
            cell_kind = cell_kind_for_command(command)
            visibility = cell_visibility_for_command(command)
            for ordinal, record in enumerate(command.records):
                content_hash = record_content_hash(
                    command=command,
                    record=record,
                    producer_source_type=producer_source_type,
                )
                cell_id = str(
                    uuid.uuid5(
                        uuid.UUID(revision_id),
                        record.record_key + content_hash,
                    )
                )
                metadata = record_metadata(
                    command=command,
                    record=record,
                    source_id=source_id,
                    revision_id=revision_id,
                )
                cursor.execute(
                    """
                    INSERT INTO cells (
                        id, tenant_id, user_id, cell_kind, source_type, source_id,
                        source_revision_id, source_record_key, source_ref, content,
                        struct_data, scope_path, content_hash, confidence, visibility,
                        updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.8, ?, datetime('now'))
                    """,
                    (
                        cell_id,
                        tenant_id,
                        command.subject.user_id,
                        cell_kind,
                        producer_source_type,
                        source_id,
                        revision_id,
                        record.record_key,
                        stable_key,
                        record.search_text,
                        json.dumps(metadata, ensure_ascii=False, sort_keys=True),
                        command.scope_path,
                        content_hash,
                        visibility,
                    ),
                )
                cell_rows.append(
                    (
                        ordinal,
                        record.record_key,
                        cell_id,
                        content_hash,
                        None,
                        None,
                        None,
                        None,
                    )
                )

            manifest_hash = _manifest_hash(cell_rows)
            cursor.execute(
                """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    resolved_adapter_name, resolved_adapter_version,
                    resolved_adapter_digest, manifest_hash, applied_outcome,
                    result_state, previous_revision_id, record_count,
                    embedding_jobs_queued
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          'active', ?, ?, 0)
                """,
                (
                    revision_id,
                    source_id,
                    tenant_id,
                    revision_number,
                    operation_id,
                    command_hash,
                    "reactivate" if outcome == "reactivated" else "ingest",
                    command.normalization_profile.profile_id,
                    command.normalization_profile.profile_version,
                    producer_source_type,
                    adapter_evidence.name if adapter_evidence is not None else None,
                    adapter_evidence.version if adapter_evidence is not None else None,
                    adapter_evidence.digest if adapter_evidence is not None else None,
                    manifest_hash,
                    outcome,
                    previous_revision_id,
                    len(cell_rows),
                ),
            )
            cursor.executemany(
                """
                INSERT INTO cell_source_revision_cells (
                    tenant_id, source_id, revision_id, ordinal, record_key,
                    cell_id, content_hash, reference_label, reference_locator,
                    reference_anchor, adapter_detail
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        tenant_id,
                        source_id,
                        revision_id,
                        ordinal,
                        record_key,
                        cell_id,
                        digest,
                        label,
                        locator,
                        anchor,
                        detail,
                    )
                    for ordinal, record_key, cell_id, digest, label, locator, anchor, detail in cell_rows
                ],
            )
            cursor.execute(
                """
                UPDATE cell_sources
                SET state = 'active', current_revision_id = ?, revision_number = ?,
                    visibility = ?, deleted_at = NULL, updated_at = datetime('now')
                WHERE tenant_id = ? AND source_id = ?
                """,
                (revision_id, revision_number, command.visibility, tenant_id, source_id),
            )
            self._remove_noncurrent_source_vectors(
                cursor,
                tenant_id=tenant_id,
                source_id=source_id,
            )
            conn.commit()
            return CellSourceResult(
                outcome=outcome,
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=(
                    uuid.UUID(previous_revision_id) if previous_revision_id is not None else None
                ),
                state="active",
                record_count=len(cell_rows),
                embedding_jobs_queued=0,
            )
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def delete_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult:
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        expected_revision_id = str(command.expected_revision_id)
        identity_hash = source_identity_hash(command)
        conn = self._get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            replay = self._replay(
                cursor,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                conn.commit()
                return replay
            source = cursor.execute(
                """
                SELECT source_id, current_revision_id, revision_number, state,
                       owner_source_type
                FROM cell_sources
                WHERE tenant_id = ? AND identity_hash = ?
                  AND current_revision_id = ?
                """,
                (tenant_id, identity_hash, expected_revision_id),
            ).fetchone()
            if source is None:
                raise StaleSourceRevisionError()
            if source["owner_source_type"] != producer_source_type:
                raise SourceLifecycleStateError(
                    message="Source producer authority does not match the aggregate owner"
                )
            if source["state"] != "active":
                raise SourceLifecycleStateError(message="Only an active source can be deleted")
            source_id = str(source["source_id"])
            revision_id = str(uuid.uuid4())
            revision_number = int(source["revision_number"]) + 1
            prior = cursor.execute(
                """
                SELECT normalization_profile_id, normalization_profile_version,
                       resolved_adapter_name, resolved_adapter_version,
                       resolved_adapter_digest
                FROM cell_source_revisions
                WHERE tenant_id = ? AND revision_id = ?
                """,
                (tenant_id, expected_revision_id),
            ).fetchone()
            if prior is None:
                raise StaleSourceRevisionError()
            cursor.execute(
                """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    resolved_adapter_name, resolved_adapter_version,
                    resolved_adapter_digest, manifest_hash, applied_outcome,
                    result_state, previous_revision_id, record_count,
                    embedding_jobs_queued
                ) VALUES (?, ?, ?, ?, ?, ?, 'delete', ?, ?, ?, ?, ?, ?, ?,
                          'deleted', 'deleted', ?, 0, 0)
                """,
                (
                    revision_id,
                    source_id,
                    tenant_id,
                    revision_number,
                    operation_id,
                    command_hash,
                    prior["normalization_profile_id"],
                    prior["normalization_profile_version"],
                    producer_source_type,
                    prior["resolved_adapter_name"],
                    prior["resolved_adapter_version"],
                    prior["resolved_adapter_digest"],
                    _manifest_hash([]),
                    expected_revision_id,
                ),
            )
            cursor.execute(
                """
                UPDATE cell_sources
                SET state = 'deleted', current_revision_id = ?, revision_number = ?,
                    deleted_at = datetime('now'), updated_at = datetime('now')
                WHERE tenant_id = ? AND source_id = ?
                """,
                (revision_id, revision_number, tenant_id, source_id),
            )
            self._remove_noncurrent_source_vectors(
                cursor,
                tenant_id=tenant_id,
                source_id=source_id,
            )
            conn.commit()
            return CellSourceResult(
                outcome="deleted",
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=uuid.UUID(expected_revision_id),
                state="deleted",
                record_count=0,
                embedding_jobs_queued=0,
            )
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def purge_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
        max_dependency_rows: int,
    ) -> CellSourceResult:
        """Physically erase bounded Brain-owned source data and retain a purge receipt."""
        if not command.purge:
            raise BrainValidationError(message="Source purge requires a purge command")
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        expected_revision_id = str(command.expected_revision_id)
        identity_hash = source_identity_hash(command)
        conn = self._get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            replay = self._replay(
                cursor,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                conn.commit()
                return replay
            source = cursor.execute(
                """
                SELECT source_id, current_revision_id, revision_number, state, owner_source_type
                FROM cell_sources
                WHERE tenant_id = ? AND identity_hash = ? AND current_revision_id = ?
                """,
                (tenant_id, identity_hash, expected_revision_id),
            ).fetchone()
            if source is None:
                raise StaleSourceRevisionError()
            if source["owner_source_type"] != producer_source_type:
                raise SourceLifecycleStateError(
                    message="Source producer authority does not match the aggregate owner"
                )
            if source["state"] == "purged":
                raise SourceLifecycleStateError(message="Source is already purged")
            source_id = str(source["source_id"])
            prior = cursor.execute(
                """
                SELECT normalization_profile_id, normalization_profile_version,
                       resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                FROM cell_source_revisions
                WHERE tenant_id = ? AND revision_id = ?
                """,
                (tenant_id, expected_revision_id),
            ).fetchone()
            if prior is None:
                raise StaleSourceRevisionError()
            dependency_row = cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM cells WHERE tenant_id = ? AND source_id = ?)
                    + (SELECT COUNT(*) FROM cell_source_revision_cells WHERE tenant_id = ? AND source_id = ?)
                    + (SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ?)
                    + (SELECT COUNT(*) FROM cell_embedding_jobs WHERE tenant_id = ? AND cell_id IN (
                        SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?
                    ))
                    + (SELECT COUNT(*) FROM cell_aliases WHERE tenant_id = ? AND node_id IN (
                        SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?
                    )) AS dependency_count
                """,
                (
                    tenant_id,
                    source_id,
                    tenant_id,
                    source_id,
                    tenant_id,
                    source_id,
                    tenant_id,
                    tenant_id,
                    source_id,
                    tenant_id,
                    tenant_id,
                    source_id,
                ),
            ).fetchone()
            dependency_count = int(dependency_row["dependency_count"])
            source_cell_rows = cursor.execute(
                "SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_id),
            ).fetchall()
            source_cell_ids = frozenset(str(row["id"]) for row in source_cell_rows)
            # CellEdge replay receipts are durable dependents when their
            # canonical command/result names one of these source Cells.
            edge_command_ids = [
                str(row["command_id"])
                for row in cursor.execute(
                    """
                    SELECT command_id, canonical_payload_bytes, result_payload
                    FROM cell_edge_commands
                    WHERE tenant_id = ?
                    """,
                    (tenant_id,),
                ).fetchall()
                if receipt_payloads_contain_cell_ids(
                    (row["canonical_payload_bytes"], row["result_payload"]),
                    source_cell_ids,
                )
            ]
            edge_ingestion_ids = [
                str(row["ingestion_id"])
                for row in cursor.execute(
                    """
                    SELECT ingestion_id, result_payload
                    FROM cell_edge_ingestions
                    WHERE tenant_id = ?
                    """,
                    (tenant_id,),
                ).fetchall()
                if receipt_payloads_contain_cell_ids((row["result_payload"],), source_cell_ids)
            ]
            dependency_count += len(edge_command_ids) + len(edge_ingestion_ids)
            edge_dependency_row = cursor.execute(
                _EDGE_DEPENDENCY_CTE
                + """
                SELECT
                    (SELECT COUNT(*) FROM cell_edges
                     WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges))
                    + (SELECT COUNT(*) FROM cell_edge_revisions
                       WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges))
                    AS dependency_count
                """,
                (tenant_id, source_id, tenant_id, tenant_id, tenant_id, tenant_id),
            ).fetchone()
            dependency_count += int(edge_dependency_row["dependency_count"])
            cell_scope = "SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?"
            if (
                cursor.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
                ).fetchone()
                is not None
            ):
                vector_dependency_row = cursor.execute(
                    f"SELECT COUNT(*) AS dependency_count FROM vec_cells WHERE node_id IN ({cell_scope})",
                    (tenant_id, source_id),
                ).fetchone()
                dependency_count += int(vector_dependency_row["dependency_count"])
            if dependency_count > max_dependency_rows:
                raise BrainValidationError(
                    message="Source purge exceeds the configured dependency bound"
                )
            revision_id = str(uuid.uuid4())
            revision_number = int(source["revision_number"]) + 1
            cursor.execute(
                """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest,
                    manifest_hash, applied_outcome, result_state, previous_revision_id,
                    record_count, embedding_jobs_queued
                ) VALUES (?, ?, ?, ?, ?, ?, 'purge', ?, ?, ?, ?, ?, ?, ?,
                          'purged', 'purged', ?, 0, 0)
                """,
                (
                    revision_id,
                    source_id,
                    tenant_id,
                    revision_number,
                    operation_id,
                    command_hash,
                    prior["normalization_profile_id"],
                    prior["normalization_profile_version"],
                    producer_source_type,
                    prior["resolved_adapter_name"],
                    prior["resolved_adapter_version"],
                    prior["resolved_adapter_digest"],
                    _manifest_hash([]),
                    expected_revision_id,
                ),
            )
            cursor.execute(
                _EDGE_DEPENDENCY_CTE
                + """
                DELETE FROM cell_edges
                WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges)
                """,
                (tenant_id, source_id, tenant_id, tenant_id, tenant_id),
            )
            if edge_command_ids:
                cursor.executemany(
                    "DELETE FROM cell_edge_commands WHERE tenant_id = ? AND command_id = ?",
                    [(tenant_id, command_id) for command_id in edge_command_ids],
                )
            if edge_ingestion_ids:
                cursor.executemany(
                    "DELETE FROM cell_edge_ingestions WHERE tenant_id = ? AND ingestion_id = ?",
                    [(tenant_id, ingestion_id) for ingestion_id in edge_ingestion_ids],
                )
            cursor.execute(
                _EDGE_DEPENDENCY_CTE
                + """
                DELETE FROM cell_edge_revisions
                WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges)
                """,
                (tenant_id, source_id, tenant_id, tenant_id, tenant_id),
            )
            cursor.execute(
                f"DELETE FROM cell_aliases WHERE tenant_id = ? AND node_id IN ({cell_scope})",
                (tenant_id, tenant_id, source_id),
            )
            cursor.execute(
                f"DELETE FROM cell_embedding_jobs WHERE tenant_id = ? AND cell_id IN ({cell_scope})",
                (tenant_id, tenant_id, source_id),
            )
            if (
                cursor.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
                ).fetchone()
                is not None
            ):
                cursor.execute(
                    f"DELETE FROM vec_cells WHERE node_id IN ({cell_scope})",
                    (tenant_id, source_id),
                )
            cursor.execute("DROP TRIGGER IF EXISTS cell_source_revision_cells_no_delete")
            cursor.execute("DROP TRIGGER IF EXISTS cell_source_revisions_no_delete")
            cursor.execute(
                "DELETE FROM cell_source_revision_cells WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_id),
            )
            cursor.execute(
                "DELETE FROM cells WHERE tenant_id = ? AND source_id = ?", (tenant_id, source_id)
            )
            cursor.execute(
                """
                UPDATE cell_sources
                SET state = 'purged', current_revision_id = ?, revision_number = ?,
                    purged_at = datetime('now'), updated_at = datetime('now')
                WHERE tenant_id = ? AND source_id = ?
                """,
                (revision_id, revision_number, tenant_id, source_id),
            )
            cursor.execute(
                "DELETE FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ? AND revision_id <> ?",
                (tenant_id, source_id, revision_id),
            )
            _restore_source_history_delete_guards(cursor)
            conn.commit()
            return CellSourceResult(
                outcome="purged",
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=uuid.UUID(expected_revision_id),
                state="purged",
                record_count=0,
                embedding_jobs_queued=0,
            )
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def current_cell_ids(
        self,
        *,
        tenant_id: str,
        cell_ids: Sequence[str],
    ) -> frozenset[str]:
        if not cell_ids:
            return frozenset()
        placeholders = ", ".join("?" for _ in cell_ids)
        conn = self._get_connection()
        try:
            rows = conn.execute(
                f"""
                SELECT cells.id FROM cells
                WHERE cells.tenant_id = ?
                  AND cells.id IN ({placeholders})
                  AND {CELL_CURRENTNESS_SQL}
                """,
                (tenant_id, *cell_ids),
            ).fetchall()
            return frozenset(str(row["id"]) for row in rows)
        finally:
            conn.close()


__all__ = ["SourceLifecycleMixin"]

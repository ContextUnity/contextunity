"""SQLite soft-deletion source-lifecycle operation."""

from __future__ import annotations

import uuid

from contextunity.core.cell_source import (
    CellSourceResult,
    DeleteCellSourceCommand,
    cell_source_command_hash,
)

from contextunity.brain.core.exceptions import SourceLifecycleStateError, StaleSourceRevisionError
from contextunity.brain.source_lifecycle import source_identity_hash

from ._source_lifecycle_common import SourceLifecycleCommonMixin, manifest_hash


class SourceLifecycleDeleteMixin(SourceLifecycleCommonMixin):
    """Mark an active source deleted while retaining immutable history."""

    async def delete_cell_source(
        self, *, command: DeleteCellSourceCommand, producer_source_type: str
    ) -> CellSourceResult:
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        expected_revision_id = str(command.expected_revision_id)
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
                """SELECT source_id, current_revision_id, revision_number, state, redaction_status, owner_source_type
                   FROM cell_sources WHERE tenant_id = ? AND identity_hash = ?
                   AND current_revision_id = ?""",
                (tenant_id, source_identity_hash(command), expected_revision_id),
            ).fetchone()
            if source is None:
                raise StaleSourceRevisionError()
            if source["owner_source_type"] != producer_source_type:
                raise SourceLifecycleStateError(
                    message="Source producer authority does not match the aggregate owner"
                )
            if source["state"] != "active":
                raise SourceLifecycleStateError(message="Only an active source can be deleted")
            source_id, revision_id = str(source["source_id"]), str(uuid.uuid4())
            revision_number = int(source["revision_number"]) + 1
            prior = cursor.execute(
                """SELECT normalization_profile_id, normalization_profile_version, redaction_status,
                   resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                   FROM cell_source_revisions WHERE tenant_id = ? AND revision_id = ?""",
                (tenant_id, expected_revision_id),
            ).fetchone()
            if prior is None:
                raise StaleSourceRevisionError()
            cursor.execute(
                """INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id,
                   revision_number, operation_id, command_hash, operation_kind,
                   normalization_profile_id, normalization_profile_version, producer_source_type,
                   redaction_status, resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest,
                   manifest_hash, applied_outcome, result_state, parent_revision_id,
                   record_count, embedding_jobs_queued) VALUES (?, ?, ?, ?, ?, ?, 'delete', ?, ?, ?, ?, ?, ?, ?, ?,
                   'deleted', 'deleted', ?, 0, 0)""",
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
                    source["redaction_status"],
                    prior["resolved_adapter_name"],
                    prior["resolved_adapter_version"],
                    prior["resolved_adapter_digest"],
                    manifest_hash([]),
                    expected_revision_id,
                ),
            )
            cursor.execute(
                """UPDATE cell_sources SET state = 'deleted', current_revision_id = ?,
                   revision_number = ?, deleted_at = datetime('now'), updated_at = datetime('now')
                   WHERE tenant_id = ? AND source_id = ?""",
                (revision_id, revision_number, tenant_id, source_id),
            )
            self._remove_noncurrent_source_vectors(cursor, tenant_id=tenant_id, source_id=source_id)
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

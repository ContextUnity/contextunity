"""SQLite physical source-purge lifecycle operation."""

from __future__ import annotations

import uuid

from contextunity.core.cell_source import (
    CellSourceResult,
    DeleteCellSourceCommand,
    cell_source_command_hash,
)

from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    StaleSourceRevisionError,
)
from contextunity.brain.source_lifecycle import source_identity_hash

from ._source_lifecycle_common import (
    SourceLifecycleCommonMixin,
    manifest_hash,
    restore_source_history_delete_guards,
)
from ._source_lifecycle_purge_dependencies import (
    base_dependency_count,
    delete_source_dependents,
    edge_dependency_count,
    has_vector_table,
    receipt_dependents,
)


class SourceLifecyclePurgeMixin(SourceLifecycleCommonMixin):
    """Erase bounded Brain-owned source data while retaining a purge receipt."""

    async def purge_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
        max_dependency_rows: int,
    ) -> CellSourceResult:
        if not command.purge:
            raise BrainValidationError(message="Source purge requires a purge command")
        tenant_id, operation_id = command.subject.tenant_id, str(command.operation_id)
        command_hash, expected_revision_id = (
            cell_source_command_hash(command),
            str(command.expected_revision_id),
        )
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
                """SELECT source_id, current_revision_id, revision_number, state, owner_source_type
                FROM cell_sources WHERE tenant_id = ? AND identity_hash = ? AND current_revision_id = ?""",
                (tenant_id, source_identity_hash(command), expected_revision_id),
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
                """SELECT normalization_profile_id, normalization_profile_version,
                resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                FROM cell_source_revisions WHERE tenant_id = ? AND revision_id = ?""",
                (tenant_id, expected_revision_id),
            ).fetchone()
            if prior is None:
                raise StaleSourceRevisionError()
            dependency_count = base_dependency_count(cursor, tenant_id, source_id)
            source_cell_ids = frozenset(
                str(row["id"])
                for row in cursor.execute(
                    "SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?",
                    (tenant_id, source_id),
                ).fetchall()
            )
            graph_rows = cursor.execute(
                """SELECT graph_cell.cell_id, graph_edge.edge_id FROM graph_enrichment_batches batch
                LEFT JOIN graph_enrichment_batch_cells graph_cell ON graph_cell.batch_id = batch.batch_id
                LEFT JOIN graph_enrichment_batch_edges graph_edge ON graph_edge.batch_id = batch.batch_id
                WHERE batch.tenant_id = ? AND batch.source_id = ?""",
                (tenant_id, source_id),
            ).fetchall()
            graph_cell_ids = frozenset(
                str(row["cell_id"]) for row in graph_rows if row["cell_id"] is not None
            )
            graph_edge_ids = frozenset(
                str(row["edge_id"]) for row in graph_rows if row["edge_id"] is not None
            )
            edge_command_ids, edge_ingestion_ids = receipt_dependents(
                cursor, tenant_id, source_cell_ids
            )
            dependency_count += len(edge_command_ids) + len(edge_ingestion_ids)
            dependency_count += edge_dependency_count(cursor, tenant_id, source_id)
            vector_cell_ids = source_cell_ids | graph_cell_ids
            if has_vector_table(cursor) and vector_cell_ids:
                placeholders = ", ".join("?" for _ in vector_cell_ids)
                dependency_count += int(
                    cursor.execute(
                        f"SELECT COUNT(*) AS dependency_count FROM vec_cells WHERE node_id IN ({placeholders})",
                        tuple(sorted(vector_cell_ids)),
                    ).fetchone()["dependency_count"]
                )
            if dependency_count > max_dependency_rows:
                raise BrainValidationError(
                    message="Source purge exceeds the configured dependency bound"
                )
            revision_id, revision_number = str(uuid.uuid4()), int(source["revision_number"]) + 1
            cursor.execute(
                """INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number,
                operation_id, command_hash, operation_kind, normalization_profile_id,
                normalization_profile_version, producer_source_type, resolved_adapter_name,
                resolved_adapter_version, resolved_adapter_digest, manifest_hash, applied_outcome,
                result_state, previous_revision_id, record_count, embedding_jobs_queued)
                VALUES (?, ?, ?, ?, ?, ?, 'purge', ?, ?, ?, ?, ?, ?, ?, 'purged', 'purged', ?, 0, 0)""",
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
                    manifest_hash([]),
                    expected_revision_id,
                ),
            )
            delete_source_dependents(
                cursor,
                tenant_id,
                source_id,
                graph_cell_ids,
                graph_edge_ids,
                vector_cell_ids,
                edge_command_ids,
                edge_ingestion_ids,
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
                """UPDATE cell_sources SET state = 'purged', current_revision_id = ?, revision_number = ?,
                purged_at = datetime('now'), updated_at = datetime('now') WHERE tenant_id = ? AND source_id = ?""",
                (revision_id, revision_number, tenant_id, source_id),
            )
            cursor.execute(
                "DELETE FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ? AND revision_id <> ?",
                (tenant_id, source_id, revision_id),
            )
            restore_source_history_delete_guards(cursor)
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

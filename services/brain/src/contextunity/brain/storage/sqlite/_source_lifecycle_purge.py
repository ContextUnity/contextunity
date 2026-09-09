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
    restore_source_history_delete_guards,
)
from ._source_lifecycle_purge_dependencies import (
    base_dependency_count,
    delete_source_dependents,
    edge_dependency_count,
    has_unsupported_engram_evidence,
    has_vector_table,
    receipt_dependents,
)
from .engram_dependency_reconciliation import inventory_reconciled_engram_dependencies


def _materialization_limit(
    *, max_dependency_rows: int, dependency_count: int, selected_count: int
) -> int:
    """Return the database-side remaining-capacity sentinel for one counted selection."""
    return max_dependency_rows - dependency_count + selected_count + 1


class SourceLifecyclePurgeMixin(SourceLifecycleCommonMixin):
    """Physically erase bounded Brain-owned source data after dependency cleanup."""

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
                "SELECT 1 FROM cell_source_revisions WHERE tenant_id = ? AND revision_id = ?",
                (tenant_id, expected_revision_id),
            ).fetchone()
            if prior is None:
                raise StaleSourceRevisionError()
            dependency_count = base_dependency_count(cursor, tenant_id, source_id)
            if dependency_count > max_dependency_rows:
                raise BrainValidationError(
                    message="Source purge exceeds the configured dependency bound"
                )
            source_cell_count = int(
                cursor.execute(
                    "SELECT COUNT(*) AS dependency_count FROM cells WHERE tenant_id = ? AND source_id = ?",
                    (tenant_id, source_id),
                ).fetchone()["dependency_count"]
            )
            source_cell_ids = frozenset(
                str(row["id"])
                for row in cursor.execute(
                    "SELECT id FROM cells WHERE tenant_id = ? AND source_id = ? ORDER BY id LIMIT ?",
                    (
                        tenant_id,
                        source_id,
                        _materialization_limit(
                            max_dependency_rows=max_dependency_rows,
                            dependency_count=dependency_count,
                            selected_count=source_cell_count,
                        ),
                    ),
                ).fetchall()
            )
            graph_cell_count = int(
                cursor.execute(
                    """SELECT COUNT(DISTINCT graph_cell.cell_id) AS dependency_count
                    FROM graph_enrichment_batch_cells graph_cell
                    JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id
                    WHERE batch.tenant_id = ? AND batch.source_id = ?""",
                    (tenant_id, source_id),
                ).fetchone()["dependency_count"]
            )
            graph_cell_rows = cursor.execute(
                """SELECT DISTINCT graph_cell.cell_id FROM graph_enrichment_batch_cells graph_cell
                JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id
                WHERE batch.tenant_id = ? AND batch.source_id = ? ORDER BY graph_cell.cell_id LIMIT ?""",
                (
                    tenant_id,
                    source_id,
                    _materialization_limit(
                        max_dependency_rows=max_dependency_rows,
                        dependency_count=dependency_count,
                        selected_count=graph_cell_count,
                    ),
                ),
            ).fetchall()
            graph_edge_count = int(
                cursor.execute(
                    """SELECT COUNT(DISTINCT graph_edge.edge_id) AS dependency_count
                    FROM graph_enrichment_batch_edges graph_edge
                    JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                    WHERE batch.tenant_id = ? AND batch.source_id = ?""",
                    (tenant_id, source_id),
                ).fetchone()["dependency_count"]
            )
            graph_edge_rows = cursor.execute(
                """SELECT DISTINCT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge
                JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                WHERE batch.tenant_id = ? AND batch.source_id = ? ORDER BY graph_edge.edge_id LIMIT ?""",
                (
                    tenant_id,
                    source_id,
                    _materialization_limit(
                        max_dependency_rows=max_dependency_rows,
                        dependency_count=dependency_count,
                        selected_count=graph_edge_count,
                    ),
                ),
            ).fetchall()
            graph_cell_ids = frozenset(str(row["cell_id"]) for row in graph_cell_rows)
            graph_edge_ids = frozenset(str(row["edge_id"]) for row in graph_edge_rows)
            edge_command_ids, edge_ingestion_ids, receipt_row_count = receipt_dependents(
                cursor,
                tenant_id,
                source_cell_ids,
                max_dependency_rows - dependency_count,
            )
            remaining_capacity = max_dependency_rows - dependency_count - receipt_row_count
            unsupported_engram_evidence, engram_evidence_audit_count = (
                has_unsupported_engram_evidence(cursor, tenant_id, remaining_capacity)
            )
            if unsupported_engram_evidence:
                raise SourceLifecycleStateError(
                    message="Engram purge dependency reconciliation is invalid"
                )
            remaining_capacity -= engram_evidence_audit_count
            doomed_engrams, engram_dependency_count = inventory_reconciled_engram_dependencies(
                cursor,
                tenant_id=tenant_id,
                source_id=source_id,
                max_dependency_rows=remaining_capacity,
            )
            dependency_count += receipt_row_count
            dependency_count += engram_evidence_audit_count
            dependency_count += edge_dependency_count(cursor, tenant_id, source_id)
            dependency_count += engram_dependency_count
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
            delete_source_dependents(
                cursor,
                tenant_id,
                source_id,
                graph_cell_ids,
                graph_edge_ids,
                vector_cell_ids,
                edge_command_ids,
                edge_ingestion_ids,
                doomed_engrams,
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
                "DELETE FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_id),
            )
            cursor.execute(
                "DELETE FROM cell_sources WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_id),
            )
            restore_source_history_delete_guards(cursor)
            conn.commit()
            return CellSourceResult(
                outcome="purged",
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(expected_revision_id),
                previous_revision_id=None,
                state="purged",
                record_count=0,
                embedding_jobs_queued=0,
            )
        except Exception:
            conn.rollback()
            restore_source_history_delete_guards(conn.cursor())
            conn.commit()
            raise
        finally:
            conn.close()

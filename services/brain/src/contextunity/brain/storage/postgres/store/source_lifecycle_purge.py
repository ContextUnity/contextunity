"""PostgreSQL physical source purge."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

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
from contextunity.brain.storage.source_purge_receipts import (
    canonical_receipt_contains_cell_ids,
    receipt_payloads_contain_cell_ids,
)

from ._cell_edges_common import acquire_mutation_locks
from .helpers import PgConnection, fetch_all, fetch_all_raw
from .source_lifecycle_common import lock_source_lifecycle
from .source_lifecycle_purge_inventory import inventory_engram_dependencies
from .source_lifecycle_purge_write import purge_source_rows

if TYPE_CHECKING:
    from .source_lifecycle_common import (
        SourceLifecycleOperationProtocol as SourceLifecycleOperationBase,
    )
else:
    from .base import PostgresStoreBase as SourceLifecycleOperationBase

_EDGE_DEPENDENCY_CTE = """
    WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
    affected_edges AS (
        SELECT edge_id FROM cell_edges WHERE tenant_id = %(tenant_id)s AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells))
        UNION SELECT revision.edge_id FROM cell_edge_revisions AS revision WHERE revision.tenant_id = %(tenant_id)s AND (
            revision.source_cell_id IN (SELECT id FROM source_cells) OR revision.target_cell_id IN (SELECT id FROM source_cells)
            OR EXISTS (SELECT 1 FROM jsonb_array_elements(revision.evidence_refs) AS evidence WHERE evidence->>'kind' = 'brain_cell' AND evidence->>'id' IN (SELECT id FROM source_cells))
            OR (revision.review->'review_ref'->>'kind' = 'brain_cell' AND revision.review->'review_ref'->>'id' IN (SELECT id FROM source_cells))
        )
    )
"""


def _materialization_limit(
    *, max_dependency_rows: int, dependency_count: int, selected_count: int
) -> int:
    """Return the database-side remaining-capacity sentinel for one counted selection."""
    return max_dependency_rows - dependency_count + selected_count + 1


async def _receipt_dependents(
    conn: PgConnection,
    *,
    tenant_id: str,
    source_cell_ids: frozenset[str],
    remaining_capacity: int,
) -> tuple[list[str], list[str], int]:
    """Return matching receipts after bounding all tenant receipt materialization."""
    original_capacity = remaining_capacity
    params = {"tenant_id": tenant_id, "limit": remaining_capacity + 1}
    command_rows = await fetch_all_raw(
        conn,
        """SELECT command_id, canonical_payload_bytes, result_payload FROM cell_edge_commands
           WHERE tenant_id = %(tenant_id)s ORDER BY command_id LIMIT %(limit)s""",
        params,
    )
    if len(command_rows) > remaining_capacity:
        raise BrainValidationError(message="Source purge exceeds the configured dependency bound")
    remaining_capacity -= len(command_rows)
    ingestion_rows = await fetch_all_raw(
        conn,
        """SELECT ingestion_id, result_payload FROM cell_edge_ingestions
           WHERE tenant_id = %(tenant_id)s ORDER BY ingestion_id LIMIT %(limit)s""",
        {**params, "limit": remaining_capacity + 1},
    )
    if len(ingestion_rows) > remaining_capacity:
        raise BrainValidationError(message="Source purge exceeds the configured dependency bound")
    try:
        commands = [
            str(row["command_id"])
            for row in command_rows
            if canonical_receipt_contains_cell_ids(
                row.get("canonical_payload_bytes"), source_cell_ids
            )
            or receipt_payloads_contain_cell_ids((row.get("result_payload"),), source_cell_ids)
        ]
        ingestions = [
            str(row["ingestion_id"])
            for row in ingestion_rows
            if receipt_payloads_contain_cell_ids((row.get("result_payload"),), source_cell_ids)
        ]
    except ValueError as exc:
        raise SourceLifecycleStateError(message="Stored CellEdge purge receipt is invalid") from exc
    return commands, ingestions, original_capacity - remaining_capacity + len(ingestion_rows)


class SourceLifecyclePurgeMixin(SourceLifecycleOperationBase):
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
        async with self._source_lifecycle_connection(
            tenant_id, user_id=command.subject.user_id
        ) as conn:
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                return replay
            sources = await fetch_all(
                conn,
                """
                SELECT source_id, current_revision_id, revision_number, state, owner_source_type FROM cell_sources
                WHERE tenant_id = %(tenant_id)s AND identity_hash = %(identity_hash)s AND current_revision_id = %(expected_revision_id)s FOR UPDATE
                """,
                {
                    "tenant_id": tenant_id,
                    "identity_hash": source_identity_hash(command),
                    "expected_revision_id": expected_revision_id,
                },
            )
            if sources:
                source_id_value = sources[0].get("source_id")
                if not isinstance(source_id_value, str):
                    raise BrainValidationError(message="Stored source_id is invalid")
                await lock_source_lifecycle(conn, tenant_id=tenant_id, source_id=source_id_value)
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                return replay
            if not sources:
                raise StaleSourceRevisionError()
            source = sources[0]
            if source.get("owner_source_type") != producer_source_type:
                raise SourceLifecycleStateError(
                    message="Source producer authority does not match the aggregate owner"
                )
            if source.get("state") == "purged":
                raise SourceLifecycleStateError(message="Source is already purged")
            source_id, revision_cell = str(source.get("source_id")), source.get("revision_number")
            if not isinstance(revision_cell, int):
                raise SourceLifecycleStateError(message="Stored source revision is invalid")
            prior_rows = await fetch_all(
                conn,
                """
                SELECT 1 AS revision_present
                FROM cell_source_revisions WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s
                """,
                {"tenant_id": tenant_id, "revision_id": expected_revision_id},
            )
            if not prior_rows:
                raise StaleSourceRevisionError()
            _ = await conn.execute(
                "SELECT set_config('app.source_purge_authorized', 'allow', true)"
            )
            dependency_rows = await fetch_all(
                conn,
                """
                SELECT (SELECT COUNT(*) FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM cell_source_revision_cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM cell_embedding_jobs WHERE tenant_id = %(tenant_id)s AND cell_id IN (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s))
                + (SELECT COUNT(*) FROM cell_aliases WHERE tenant_id = %(tenant_id)s AND node_id IN (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s))
                + (SELECT COUNT(*) FROM graph_enrichment_heads WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM graph_enrichment_batches WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM graph_enrichment_batch_cells graph_cell JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM cells WHERE tenant_id = %(tenant_id)s AND id IN (SELECT DISTINCT graph_cell.cell_id FROM graph_enrichment_batch_cells graph_cell JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s) AND (source_id IS NULL OR source_id <> %(source_id)s))
                + (SELECT COUNT(*) FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s)
                + (SELECT COUNT(*) FROM cell_edges WHERE tenant_id = %(tenant_id)s AND edge_id IN (SELECT DISTINCT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s))
                + (SELECT COUNT(*) FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND edge_id IN (SELECT DISTINCT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s)) AS dependency_count
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            dependency_count = (
                dependency_rows[0].get("dependency_count") if dependency_rows else None
            )
            if not isinstance(dependency_count, int):
                raise SourceLifecycleStateError(
                    message="Stored purge dependency inventory is invalid"
                )
            if dependency_count > max_dependency_rows:
                raise BrainValidationError(
                    message="Source purge exceeds the configured dependency bound"
                )
            source_cell_count_rows = await fetch_all(
                conn,
                """SELECT COUNT(*)::integer AS dependency_count FROM cells
                   WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s""",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            source_cell_count = source_cell_count_rows[0].get("dependency_count")
            if not isinstance(source_cell_count, int):
                raise SourceLifecycleStateError(
                    message="Stored purge dependency inventory is invalid"
                )
            cell_rows = await fetch_all(
                conn,
                """SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                   ORDER BY id LIMIT %(limit)s""",
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "limit": _materialization_limit(
                        max_dependency_rows=max_dependency_rows,
                        dependency_count=dependency_count,
                        selected_count=source_cell_count,
                    ),
                },
            )
            source_cell_ids = frozenset(
                str(row.get("id")) for row in cell_rows if isinstance(row.get("id"), str)
            )
            graph_cell_count_rows = await fetch_all(
                conn,
                """SELECT COUNT(DISTINCT graph_cell.cell_id)::integer AS dependency_count
                   FROM graph_enrichment_batch_cells graph_cell
                   JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id
                   WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s""",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            graph_cell_count = graph_cell_count_rows[0].get("dependency_count")
            if not isinstance(graph_cell_count, int):
                raise SourceLifecycleStateError(
                    message="Stored purge dependency inventory is invalid"
                )
            graph_cell_rows = await fetch_all_raw(
                conn,
                """
                SELECT DISTINCT graph_cell.cell_id FROM graph_enrichment_batch_cells graph_cell
                JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id
                WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s
                ORDER BY graph_cell.cell_id LIMIT %(limit)s
                """,
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "limit": _materialization_limit(
                        max_dependency_rows=max_dependency_rows,
                        dependency_count=dependency_count,
                        selected_count=graph_cell_count,
                    ),
                },
            )
            graph_edge_count_rows = await fetch_all(
                conn,
                """SELECT COUNT(DISTINCT graph_edge.edge_id)::integer AS dependency_count
                   FROM graph_enrichment_batch_edges graph_edge
                   JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                   WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s""",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            graph_edge_count = graph_edge_count_rows[0].get("dependency_count")
            if not isinstance(graph_edge_count, int):
                raise SourceLifecycleStateError(
                    message="Stored purge dependency inventory is invalid"
                )
            graph_edge_rows = await fetch_all_raw(
                conn,
                """
                SELECT DISTINCT graph_edge.edge_id::text AS edge_id FROM graph_enrichment_batch_edges graph_edge
                JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s
                ORDER BY edge_id LIMIT %(limit)s
                """,
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "limit": _materialization_limit(
                        max_dependency_rows=max_dependency_rows,
                        dependency_count=dependency_count,
                        selected_count=graph_edge_count,
                    ),
                },
            )
            graph_cell_ids = frozenset(
                cell_id for row in graph_cell_rows if isinstance(cell_id := row.get("cell_id"), str)
            )
            graph_edge_ids = frozenset(
                edge_id for row in graph_edge_rows if isinstance(edge_id := row.get("edge_id"), str)
            )
            edge_command_ids, edge_ingestion_ids, receipt_row_count = await _receipt_dependents(
                conn,
                tenant_id=tenant_id,
                source_cell_ids=source_cell_ids,
                remaining_capacity=max_dependency_rows - dependency_count,
            )
            remaining_capacity = max_dependency_rows - dependency_count - receipt_row_count
            (
                doomed_engrams,
                pre_lock_engram_inventory_count,
                unsupported_engram_evidence,
            ) = await inventory_engram_dependencies(
                conn,
                tenant_id=tenant_id,
                source_id=source_id,
                max_dependency_rows=remaining_capacity,
            )
            if unsupported_engram_evidence:
                raise SourceLifecycleStateError(
                    message="Engram purge dependency reconciliation is invalid"
                )
            await acquire_mutation_locks(
                conn,
                {f"engram-aggregate:{tenant_id}:{engram_id}" for engram_id in doomed_engrams},
            )
            remaining_capacity = (
                max_dependency_rows
                - dependency_count
                - receipt_row_count
                - pre_lock_engram_inventory_count
            )
            (
                doomed_engrams,
                post_lock_engram_inventory_count,
                unsupported_engram_evidence,
            ) = await inventory_engram_dependencies(
                conn,
                tenant_id=tenant_id,
                source_id=source_id,
                max_dependency_rows=remaining_capacity,
            )
            if unsupported_engram_evidence:
                raise SourceLifecycleStateError(
                    message="Engram purge dependency reconciliation is invalid"
                )
            edge_rows = await fetch_all(
                conn,
                _EDGE_DEPENDENCY_CTE
                + """
                SELECT (SELECT COUNT(*)::integer FROM cell_edges WHERE tenant_id = %(tenant_id)s AND edge_id IN (SELECT edge_id FROM affected_edges) AND edge_id NOT IN (SELECT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s))
                + (SELECT COUNT(*)::integer FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND edge_id IN (SELECT edge_id FROM affected_edges) AND edge_id NOT IN (SELECT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s)) AS dependency_count
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            edge_count = edge_rows[0].get("dependency_count") if edge_rows else None
            if not isinstance(edge_count, int):
                raise SourceLifecycleStateError(
                    message="Stored CellEdge purge dependency inventory is invalid"
                )
            if (
                dependency_count
                + receipt_row_count
                + edge_count
                + pre_lock_engram_inventory_count
                + post_lock_engram_inventory_count
                > max_dependency_rows
            ):
                raise BrainValidationError(
                    message="Source purge exceeds the configured dependency bound"
                )
            await purge_source_rows(
                conn=conn,
                tenant_id=tenant_id,
                source_id=source_id,
                graph_cell_ids=graph_cell_ids,
                graph_edge_ids=graph_edge_ids,
                edge_command_ids=edge_command_ids,
                edge_ingestion_ids=edge_ingestion_ids,
                doomed_engrams=doomed_engrams,
            )
            return CellSourceResult(
                outcome="purged",
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(expected_revision_id),
                previous_revision_id=None,
                state="purged",
                record_count=0,
                embedding_jobs_queued=0,
            )

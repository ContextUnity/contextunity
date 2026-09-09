"""SQLite source-purge dependency accounting and deletion."""

from __future__ import annotations

import sqlite3

from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.storage.source_purge_receipts import (
    canonical_receipt_contains_cell_ids,
    is_supported_engram_evidence_reference,
    receipt_payloads_contain_cell_ids,
)

_EDGE_DEPENDENCY_CTE = """
    WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?),
    affected_edges AS (
        SELECT edge_id FROM cell_edges WHERE tenant_id = ? AND (
            source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells)
        ) UNION SELECT revision.edge_id FROM cell_edge_revisions AS revision
        WHERE revision.tenant_id = ? AND (
            revision.source_cell_id IN (SELECT id FROM source_cells)
            OR revision.target_cell_id IN (SELECT id FROM source_cells)
            OR EXISTS (SELECT 1 FROM json_each(revision.evidence_refs) AS evidence
                WHERE json_extract(evidence.value, '$.kind') = 'brain_cell'
                AND json_extract(evidence.value, '$.id') IN (SELECT id FROM source_cells))
            OR (json_extract(revision.review, '$.review_ref.kind') = 'brain_cell'
                AND json_extract(revision.review, '$.review_ref.id') IN (SELECT id FROM source_cells))
        )
    )
"""


def has_vector_table(cursor: sqlite3.Cursor) -> bool:
    return (
        cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
        ).fetchone()
        is not None
    )


def base_dependency_count(cursor: sqlite3.Cursor, tenant_id: str, source_id: str) -> int:
    row = cursor.execute(
        """SELECT
        (SELECT COUNT(*) FROM cells WHERE tenant_id = ? AND source_id = ?) +
        (SELECT COUNT(*) FROM cell_source_revision_cells WHERE tenant_id = ? AND source_id = ?) +
        (SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ?) +
        (SELECT COUNT(*) FROM cell_embedding_jobs WHERE tenant_id = ? AND cell_id IN (SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?)) +
        (SELECT COUNT(*) FROM cell_aliases WHERE tenant_id = ? AND node_id IN (SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?)) +
        (SELECT COUNT(*) FROM graph_enrichment_heads WHERE tenant_id = ? AND source_id = ?) +
        (SELECT COUNT(*) FROM graph_enrichment_jobs WHERE tenant_id = ? AND source_id = ?) +
        (SELECT COUNT(*) FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?) +
        (SELECT COUNT(*) FROM graph_enrichment_batch_cells WHERE tenant_id = ? AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?)) +
        (SELECT COUNT(*) FROM cells WHERE tenant_id = ? AND id IN (SELECT DISTINCT cell_id FROM graph_enrichment_batch_cells WHERE tenant_id = ? AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?)) AND (source_id IS NULL OR source_id <> ?)) +
        (SELECT COUNT(*) FROM graph_enrichment_batch_edges WHERE tenant_id = ? AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?)) +
        (SELECT COUNT(*) FROM cell_edges WHERE tenant_id = ? AND edge_id IN (SELECT DISTINCT edge_id FROM graph_enrichment_batch_edges WHERE tenant_id = ? AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?))) +
        (SELECT COUNT(*) FROM cell_edge_revisions WHERE tenant_id = ? AND edge_id IN (SELECT DISTINCT edge_id FROM graph_enrichment_batch_edges WHERE tenant_id = ? AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?))) AS dependency_count""",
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
            tenant_id,
            source_id,
            source_id,
            tenant_id,
            tenant_id,
            source_id,
            tenant_id,
            tenant_id,
            tenant_id,
            source_id,
            tenant_id,
            tenant_id,
            tenant_id,
            source_id,
        ),
    ).fetchone()
    return int(row["dependency_count"])


def receipt_dependents(
    cursor: sqlite3.Cursor,
    tenant_id: str,
    source_cell_ids: frozenset[str],
    remaining_capacity: int,
) -> tuple[list[str], list[str], int]:
    """Return matching receipts after bounding all tenant receipt materialization."""
    limit = remaining_capacity + 1
    command_rows = cursor.execute(
        """SELECT command_id, canonical_payload_bytes, result_payload FROM cell_edge_commands
           WHERE tenant_id = ? ORDER BY command_id LIMIT ?""",
        (tenant_id, limit),
    ).fetchall()
    if len(command_rows) > remaining_capacity:
        raise BrainValidationError(message="Source purge exceeds the configured dependency bound")
    remaining_capacity -= len(command_rows)
    ingestion_rows = cursor.execute(
        """SELECT ingestion_id, result_payload FROM cell_edge_ingestions
           WHERE tenant_id = ? ORDER BY ingestion_id LIMIT ?""",
        (tenant_id, remaining_capacity + 1),
    ).fetchall()
    if len(ingestion_rows) > remaining_capacity:
        raise BrainValidationError(message="Source purge exceeds the configured dependency bound")
    try:
        commands = [
            str(row["command_id"])
            for row in command_rows
            if canonical_receipt_contains_cell_ids(row["canonical_payload_bytes"], source_cell_ids)
            or receipt_payloads_contain_cell_ids((row["result_payload"],), source_cell_ids)
        ]
        ingestions = [
            str(row["ingestion_id"])
            for row in ingestion_rows
            if receipt_payloads_contain_cell_ids((row["result_payload"],), source_cell_ids)
        ]
    except ValueError as exc:
        raise SourceLifecycleStateError(message="Stored CellEdge purge receipt is invalid") from exc
    return commands, ingestions, limit - 1 - remaining_capacity + len(ingestion_rows)


def has_unsupported_engram_evidence(
    cursor: sqlite3.Cursor, tenant_id: str, remaining_capacity: int
) -> tuple[bool, int]:
    """Validate a bounded, deterministic tenant evidence inventory before mutation."""
    rows = cursor.execute(
        """SELECT reference_json FROM engram_evidence WHERE tenant_id = ?
           ORDER BY engram_id, revision, ordinal LIMIT ?""",
        (tenant_id, remaining_capacity + 1),
    ).fetchall()
    if len(rows) > remaining_capacity:
        raise BrainValidationError(message="Source purge exceeds the configured dependency bound")
    return (
        any(not is_supported_engram_evidence_reference(row["reference_json"]) for row in rows),
        len(rows),
    )


def edge_dependency_count(cursor: sqlite3.Cursor, tenant_id: str, source_id: str) -> int:
    row = cursor.execute(
        _EDGE_DEPENDENCY_CTE
        + """SELECT (SELECT COUNT(*) FROM cell_edges WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges) AND edge_id NOT IN (SELECT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = ? AND batch.source_id = ?)) + (SELECT COUNT(*) FROM cell_edge_revisions WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges) AND edge_id NOT IN (SELECT graph_edge.edge_id FROM graph_enrichment_batch_edges graph_edge JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id WHERE batch.tenant_id = ? AND batch.source_id = ?)) AS dependency_count""",
        (
            tenant_id,
            source_id,
            tenant_id,
            tenant_id,
            tenant_id,
            tenant_id,
            source_id,
            tenant_id,
            tenant_id,
            source_id,
        ),
    ).fetchone()
    return int(row["dependency_count"])


def delete_source_dependents(
    cursor: sqlite3.Cursor,
    tenant_id: str,
    source_id: str,
    graph_cell_ids: frozenset[str],
    graph_edge_ids: frozenset[str],
    vector_cell_ids: frozenset[str],
    edge_command_ids: list[str],
    edge_ingestion_ids: list[str],
    doomed_engrams: frozenset[str],
) -> None:
    if doomed_engrams:
        placeholders = ", ".join("?" for _ in doomed_engrams)
        cursor.execute(
            "DELETE FROM engram_transitions WHERE tenant_id = ? "
            f"AND (engram_id IN ({placeholders}) OR successor_engram_id IN ({placeholders}))",
            (tenant_id, *sorted(doomed_engrams), *sorted(doomed_engrams)),
        )
        for table in (
            "engram_replays",
            "engram_links",
            "engram_evidence",
            "engram_dependencies",
            "engram_revisions",
            "engrams",
        ):
            cursor.execute(
                f"DELETE FROM {table} WHERE tenant_id = ? AND engram_id IN ({placeholders})",
                (tenant_id, *sorted(doomed_engrams)),
            )
    cursor.execute(
        _EDGE_DEPENDENCY_CTE
        + "DELETE FROM cell_edges WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges)",
        (tenant_id, source_id, tenant_id, tenant_id, tenant_id),
    )
    if graph_edge_ids:
        placeholders = ", ".join("?" for _ in graph_edge_ids)
        cursor.execute(
            f"DELETE FROM cell_edges WHERE tenant_id = ? AND edge_id IN ({placeholders})",
            (tenant_id, *sorted(graph_edge_ids)),
        )
    cursor.execute(
        "DELETE FROM graph_enrichment_heads WHERE tenant_id = ? AND source_id = ?",
        (tenant_id, source_id),
    )
    cursor.execute(
        "DELETE FROM graph_enrichment_batch_edges WHERE tenant_id = ? "
        "AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches "
        "WHERE tenant_id = ? AND source_id = ?)",
        (tenant_id, tenant_id, source_id),
    )
    cursor.execute(
        "DELETE FROM graph_enrichment_batch_cells WHERE tenant_id = ? "
        "AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches "
        "WHERE tenant_id = ? AND source_id = ?)",
        (tenant_id, tenant_id, source_id),
    )
    cursor.execute(
        "DELETE FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ?",
        (tenant_id, source_id),
    )
    cursor.execute(
        "DELETE FROM graph_enrichment_jobs WHERE tenant_id = ? AND source_id = ?",
        (tenant_id, source_id),
    )
    if graph_edge_ids:
        placeholders = ", ".join("?" for _ in graph_edge_ids)
        cursor.execute(
            f"DELETE FROM cell_edge_revisions WHERE tenant_id = ? AND edge_id IN ({placeholders})",
            (tenant_id, *sorted(graph_edge_ids)),
        )
    cursor.execute(
        _EDGE_DEPENDENCY_CTE
        + "DELETE FROM cell_edge_revisions WHERE tenant_id = ? AND edge_id IN (SELECT edge_id FROM affected_edges)",
        (tenant_id, source_id, tenant_id, tenant_id, tenant_id),
    )
    if vector_cell_ids and has_vector_table(cursor):
        placeholders = ", ".join("?" for _ in vector_cell_ids)
        cursor.execute(
            f"DELETE FROM vec_cells WHERE node_id IN ({placeholders})",
            tuple(sorted(vector_cell_ids)),
        )
    if graph_cell_ids:
        placeholders = ", ".join("?" for _ in graph_cell_ids)
        cursor.execute(
            f"DELETE FROM cells WHERE tenant_id = ? AND id IN ({placeholders})",
            (tenant_id, *sorted(graph_cell_ids)),
        )
    cursor.executemany(
        "DELETE FROM cell_edge_commands WHERE tenant_id = ? AND command_id = ?",
        [(tenant_id, command_id) for command_id in edge_command_ids],
    )
    cursor.executemany(
        "DELETE FROM cell_edge_ingestions WHERE tenant_id = ? AND ingestion_id = ?",
        [(tenant_id, ingestion_id) for ingestion_id in edge_ingestion_ids],
    )
    cell_scope = "SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?"
    cursor.execute(
        f"DELETE FROM cell_aliases WHERE tenant_id = ? AND node_id IN ({cell_scope})",
        (tenant_id, tenant_id, source_id),
    )
    cursor.execute(
        f"DELETE FROM cell_embedding_jobs WHERE tenant_id = ? AND cell_id IN ({cell_scope})",
        (tenant_id, tenant_id, source_id),
    )

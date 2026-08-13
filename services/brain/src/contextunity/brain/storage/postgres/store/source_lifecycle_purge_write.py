"""PostgreSQL source purge mutation statements."""

from __future__ import annotations

import uuid

from contextunity.core.types import JsonDict

from .helpers import PgConnection
from .source_lifecycle_common import manifest_hash

_EDGE_DEPENDENCY_CTE = """
    WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
    affected_edges AS (
        SELECT edge_id FROM cell_edges WHERE tenant_id = %(tenant_id)s AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells))
        UNION SELECT revision.edge_id FROM cell_edge_revisions AS revision WHERE revision.tenant_id = %(tenant_id)s AND (
            revision.source_cell_id IN (SELECT id FROM source_cells) OR revision.target_cell_id IN (SELECT id FROM source_cells)
            OR EXISTS (SELECT 1 FROM jsonb_array_elements(revision.evidence_refs) AS evidence WHERE evidence->>'kind' = 'brain_cell' AND evidence->>'id' IN (SELECT id FROM source_cells))
        )
    )
"""


async def purge_source_rows(
    *,
    conn: PgConnection,
    tenant_id: str,
    source_id: str,
    revision_cell: int,
    prior: JsonDict,
    operation_id: str,
    command_hash: str,
    expected_revision_id: str,
    producer_source_type: str,
    graph_cell_ids: frozenset[str],
    graph_edge_ids: frozenset[str],
    edge_command_ids: list[str],
    edge_ingestion_ids: list[str],
) -> str:
    """Write the bounded source purge and return its terminal revision ID."""
    revision_id = str(uuid.uuid4())
    await conn.execute(
        """
        INSERT INTO cell_source_revisions (
            revision_id, source_id, tenant_id, revision_number, operation_id, command_hash,
            operation_kind, normalization_profile_id, normalization_profile_version,
            producer_source_type, resolved_adapter_name, resolved_adapter_version,
            resolved_adapter_digest, manifest_hash, applied_outcome, result_state,
            previous_revision_id, record_count, embedding_jobs_queued
        ) VALUES (
            %(revision_id)s, %(source_id)s, %(tenant_id)s, %(revision_number)s,
            %(operation_id)s, %(command_hash)s, 'purge', %(profile_id)s,
            %(profile_version)s, %(producer_source_type)s, %(adapter_name)s,
            %(adapter_version)s, %(adapter_digest)s, %(manifest_hash)s,
            'purged', 'purged', %(previous_revision_id)s, 0, 0
        )
        """,
        {
            "revision_id": revision_id,
            "source_id": source_id,
            "tenant_id": tenant_id,
            "revision_number": revision_cell + 1,
            "operation_id": operation_id,
            "command_hash": command_hash,
            "profile_id": prior.get("normalization_profile_id"),
            "profile_version": prior.get("normalization_profile_version"),
            "producer_source_type": producer_source_type,
            "adapter_name": prior.get("resolved_adapter_name"),
            "adapter_version": prior.get("resolved_adapter_version"),
            "adapter_digest": prior.get("resolved_adapter_digest"),
            "manifest_hash": manifest_hash([]),
            "previous_revision_id": expected_revision_id,
        },
    )
    await conn.execute(
        _EDGE_DEPENDENCY_CTE
        + """
        DELETE FROM cell_edges
        WHERE tenant_id = %(tenant_id)s AND edge_id IN (SELECT edge_id FROM affected_edges)
        """,
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    if graph_edge_ids:
        await conn.execute(
            "DELETE FROM cell_edges WHERE tenant_id = %(tenant_id)s AND edge_id = ANY(%(edge_ids)s::uuid[])",
            {"tenant_id": tenant_id, "edge_ids": list(graph_edge_ids)},
        )
    await conn.execute(
        "DELETE FROM graph_enrichment_heads WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    for table in ("graph_enrichment_batch_edges", "graph_enrichment_batch_cells"):
        await conn.execute(
            f"DELETE FROM {table} WHERE tenant_id = %(tenant_id)s AND batch_id IN "
            "(SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = %(tenant_id)s "
            "AND source_id = %(source_id)s)",
            {"tenant_id": tenant_id, "source_id": source_id},
        )
    for table in ("graph_enrichment_batches", "graph_enrichment_jobs"):
        await conn.execute(
            f"DELETE FROM {table} WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
            {"tenant_id": tenant_id, "source_id": source_id},
        )
    if graph_edge_ids:
        await conn.execute(
            "DELETE FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND edge_id = ANY(%(edge_ids)s::uuid[])",
            {"tenant_id": tenant_id, "edge_ids": list(graph_edge_ids)},
        )
    await conn.execute(
        _EDGE_DEPENDENCY_CTE
        + """
        DELETE FROM cell_edge_revisions
        WHERE tenant_id = %(tenant_id)s AND edge_id IN (SELECT edge_id FROM affected_edges)
        """,
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    if graph_cell_ids:
        await conn.execute(
            "DELETE FROM cells WHERE tenant_id = %(tenant_id)s AND id = ANY(%(cell_ids)s::text[])",
            {"tenant_id": tenant_id, "cell_ids": list(graph_cell_ids)},
        )
    if edge_command_ids:
        await conn.execute(
            "DELETE FROM cell_edge_commands WHERE tenant_id = %(tenant_id)s AND command_id = ANY(%(command_ids)s::uuid[])",
            {"tenant_id": tenant_id, "command_ids": edge_command_ids},
        )
    if edge_ingestion_ids:
        await conn.execute(
            "DELETE FROM cell_edge_ingestions WHERE tenant_id = %(tenant_id)s AND ingestion_id = ANY(%(ingestion_ids)s::uuid[])",
            {"tenant_id": tenant_id, "ingestion_ids": edge_ingestion_ids},
        )
    cell_scope = (
        "SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s"
    )
    await conn.execute(
        f"DELETE FROM cell_aliases WHERE tenant_id = %(tenant_id)s AND node_id IN ({cell_scope})",
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    await conn.execute(
        f"DELETE FROM cell_embedding_jobs WHERE tenant_id = %(tenant_id)s AND cell_id IN ({cell_scope})",
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    await conn.execute(
        "DELETE FROM cell_source_revision_cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    await conn.execute(
        "DELETE FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    await conn.execute(
        """
        UPDATE cell_sources SET state = 'purged', current_revision_id = %(revision_id)s,
            revision_number = %(revision_number)s, purged_at = now(), updated_at = now()
        WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
        """,
        {
            "revision_id": revision_id,
            "revision_number": revision_cell + 1,
            "tenant_id": tenant_id,
            "source_id": source_id,
        },
    )
    await conn.execute(
        """
        DELETE FROM cell_source_revisions
        WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
          AND revision_id <> %(purge_revision_id)s
        """,
        {"tenant_id": tenant_id, "source_id": source_id, "purge_revision_id": revision_id},
    )
    return revision_id

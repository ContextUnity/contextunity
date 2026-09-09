"""PostgreSQL source purge mutation statements."""

from __future__ import annotations

from .helpers import PgConnection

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


async def purge_source_rows(
    *,
    conn: PgConnection,
    tenant_id: str,
    source_id: str,
    graph_cell_ids: frozenset[str],
    graph_edge_ids: frozenset[str],
    edge_command_ids: list[str],
    edge_ingestion_ids: list[str],
    doomed_engrams: frozenset[str],
) -> None:
    """Physically delete the bounded source aggregate and its Brain-owned dependents."""
    if doomed_engrams:
        await conn.execute(
            """
            DELETE FROM engram_transitions
            WHERE tenant_id = %(tenant_id)s
              AND (
                  engram_id = ANY(%(engram_ids)s::uuid[])
                  OR successor_engram_id = ANY(%(engram_ids)s::uuid[])
              )
            """,
            {"tenant_id": tenant_id, "engram_ids": list(doomed_engrams)},
        )
        for table in (
            "engram_replays",
            "engram_links",
            "engram_evidence",
            "engram_dependencies",
            "engram_revisions",
            "engrams",
        ):
            await conn.execute(
                f"DELETE FROM {table} WHERE tenant_id = %(tenant_id)s "
                "AND engram_id = ANY(%(engram_ids)s::uuid[])",
                {"tenant_id": tenant_id, "engram_ids": list(doomed_engrams)},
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
        DELETE FROM cell_source_revisions
        WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
        """,
        {"tenant_id": tenant_id, "source_id": source_id},
    )
    await conn.execute(
        "DELETE FROM cell_sources WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
        {"tenant_id": tenant_id, "source_id": source_id},
    )

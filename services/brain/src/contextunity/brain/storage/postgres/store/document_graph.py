"""Strict PostgreSQL read projection for private revision-bound document graphs."""

from __future__ import annotations

from hashlib import sha256

from contextunity.core.parsing import json_loads

from contextunity.brain.graph_enrichment import (
    CurrentDerivedDocumentGraph,
    DerivedDocumentGraphBatch,
    GraphUnavailable,
)

from .base import PostgresStoreBase
from .helpers import fetch_all_raw


class DocumentGraphReaderMixin(PostgresStoreBase):
    """Read under concrete tenant and user RLS context with source-head fencing."""

    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> CurrentDerivedDocumentGraph | GraphUnavailable:
        """Return only a current graph whose source, batch, and mappings all agree."""
        if not tenant_id or not user_id or not source_id:
            return GraphUnavailable()
        try:
            return await self._read_current_document_graph(
                tenant_id=tenant_id,
                user_id=user_id,
                source_id=source_id,
            )
        except Exception:
            return GraphUnavailable()

    async def _read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> CurrentDerivedDocumentGraph | GraphUnavailable:
        """Read after the public private-reader boundary has installed containment."""
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            source_rows = await fetch_all_raw(
                conn,
                """
                SELECT source.user_id, source.visibility, source.scope_path::text AS scope_path,
                       source.current_revision_id, batch.batch_digest, batch.canonical_bytes
                FROM cell_sources AS source
                JOIN graph_enrichment_heads AS head
                  ON head.tenant_id = source.tenant_id AND head.source_id = source.source_id
                JOIN graph_enrichment_batches AS batch
                  ON batch.tenant_id = head.tenant_id AND batch.source_id = head.source_id
                 AND batch.source_revision_id = head.source_revision_id AND batch.batch_id = head.batch_id
                JOIN graph_enrichment_jobs AS job
                  ON job.tenant_id = batch.tenant_id AND job.source_id = batch.source_id
                 AND job.source_revision_id = batch.source_revision_id AND job.job_id = batch.job_id
                 AND job.state = 'published'
                WHERE source.tenant_id = %(tenant_id)s AND source.source_id = %(source_id)s
                  AND source.state = 'active' AND source.current_revision_id = head.source_revision_id
                  AND source.current_revision_id = batch.source_revision_id AND source.user_id IS NOT NULL
                  AND (source.visibility = 'tenant' OR source.user_id = %(user_id)s)
                """,
                {"tenant_id": tenant_id, "source_id": source_id, "user_id": user_id},
            )
            if len(source_rows) != 1:
                return GraphUnavailable()
            source = source_rows[0]
            canonical_bytes = source["canonical_bytes"]
            if isinstance(canonical_bytes, memoryview):
                canonical_bytes = canonical_bytes.tobytes()
            if not isinstance(canonical_bytes, bytes):
                return GraphUnavailable()
            try:
                payload = json_loads(canonical_bytes)
                if not isinstance(payload, dict):
                    return GraphUnavailable()
                payload["batch_bytes"] = len(canonical_bytes)
                batch = DerivedDocumentGraphBatch.model_validate(payload)
            except (TypeError, ValueError):
                return GraphUnavailable()
            if batch.batch_digest() != source["batch_digest"]:
                return GraphUnavailable()
            expected_visibility = "private" if source["visibility"] == "user" else "tenant"
            manifest_rows = await fetch_all_raw(
                conn,
                """SELECT record_key, cell_id, content_hash FROM cell_source_revision_cells
                   WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                     AND revision_id = %(revision_id)s""",
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "revision_id": source["current_revision_id"],
                },
            )
            manifest = {
                (str(row["record_key"]), str(row["cell_id"]), str(row["content_hash"]))
                for row in manifest_rows
            }
            nodes = batch.nodes
            if len(nodes) != len(manifest) or any(
                node.tenant_id != tenant_id
                or str(node.source_id) != source_id
                or str(node.source_revision_id) != str(source["current_revision_id"])
                or str(node.scope_path) != source["scope_path"]
                or node.visibility != expected_visibility
                or sha256(node.content.encode("utf-8")).hexdigest() != node.content_hash
                or (node.record_key, str(node.manifest_cell_id), node.content_hash) not in manifest
                for node in nodes
            ):
                return GraphUnavailable()
            mapping_rows = await fetch_all_raw(
                conn,
                """
                SELECT mapping.source_local_node_key, mapping.cell_id, mapping.content_hash,
                       cell.user_id, cell.source_id, cell.source_revision_id, cell.source_record_key,
                       cell.content_hash AS cell_content_hash,
                       cell.scope_path::text AS scope_path, cell.visibility
                FROM graph_enrichment_batch_cells AS mapping
                JOIN cells AS cell ON cell.tenant_id = mapping.tenant_id AND cell.id = mapping.cell_id
                JOIN graph_enrichment_heads AS head
                  ON head.tenant_id = mapping.tenant_id AND head.source_id = mapping.source_id
                 AND head.batch_id = mapping.batch_id
                WHERE mapping.tenant_id = %(tenant_id)s AND mapping.source_id = %(source_id)s
                  AND mapping.source_revision_id = %(revision_id)s
                """,
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "revision_id": source["current_revision_id"],
                },
            )
            expected_nodes = {
                (node.source_local_node_key, str(node.cell_id), node.content_hash) for node in nodes
            }
            actual_nodes = {
                (str(row["source_local_node_key"]), str(row["cell_id"]), str(row["content_hash"]))
                for row in mapping_rows
            }
            if actual_nodes != expected_nodes or any(
                str(row["source_id"]) != source_id
                or str(row["source_revision_id"]) != str(source["current_revision_id"])
                or str(row["source_record_key"])
                != next(
                    node.record_key
                    for node in nodes
                    if node.source_local_node_key == str(row["source_local_node_key"])
                )
                or row["user_id"] != source["user_id"]
                or row["scope_path"] != source["scope_path"]
                or row["visibility"] != expected_visibility
                or row["cell_content_hash"] != row["content_hash"]
                for row in mapping_rows
            ):
                return GraphUnavailable()
            edge_rows = await fetch_all_raw(
                conn,
                """
                SELECT mapping.source_local_node_key, mapping.target_local_node_key, mapping.relation,
                       revision.source_cell_id, revision.target_cell_id, revision.relation AS revision_relation
                FROM graph_enrichment_batch_edges AS mapping
                JOIN cell_edge_revisions AS revision
                  ON revision.tenant_id = mapping.tenant_id AND revision.edge_id = mapping.edge_id
                 AND revision.revision_id = mapping.revision_id
                JOIN graph_enrichment_heads AS head
                  ON head.tenant_id = mapping.tenant_id AND head.source_id = mapping.source_id
                 AND head.batch_id = mapping.batch_id
                WHERE mapping.tenant_id = %(tenant_id)s AND mapping.source_id = %(source_id)s
                  AND mapping.source_revision_id = %(revision_id)s
                """,
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "revision_id": source["current_revision_id"],
                },
            )
            node_ids = {node.source_local_node_key: str(node.cell_id) for node in nodes}
            expected_edges = {
                (edge.source_local_node_key, edge.target_local_node_key, edge.relation.value)
                for edge in batch.edges
            }
            actual_edges = {
                (
                    str(row["source_local_node_key"]),
                    str(row["target_local_node_key"]),
                    str(row["relation"]),
                )
                for row in edge_rows
            }
            if actual_edges != expected_edges or any(
                row["revision_relation"] != row["relation"]
                or str(row["source_cell_id"]) != node_ids.get(str(row["source_local_node_key"]))
                or str(row["target_cell_id"]) != node_ids.get(str(row["target_local_node_key"]))
                for row in edge_rows
            ):
                return GraphUnavailable()
            return CurrentDerivedDocumentGraph(
                tenant_id=tenant_id,
                source_id=batch.source_id,
                source_revision_id=batch.source_revision_id,
                batch_digest=batch.batch_digest(),
                nodes=nodes,
                edges=batch.edges,
            )


__all__ = ["DocumentGraphReaderMixin"]

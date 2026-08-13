"""Strict local read projection for private revision-bound document graphs."""

from __future__ import annotations

from hashlib import sha256

from contextunity.core.parsing import json_loads

from contextunity.brain.graph_enrichment import (
    CurrentDerivedDocumentGraph,
    DerivedDocumentGraphBatch,
    GraphUnavailable,
)

from .connection import SqliteConnectionMixin


class DocumentGraphReaderMixin(SqliteConnectionMixin):
    """Mirror the Postgres private-reader authorization and currentness fence."""

    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> CurrentDerivedDocumentGraph | GraphUnavailable:
        """Contain every backend failure as the only private unavailable result."""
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
        """Return only a fully current, scoped, and provenance-validated graph."""
        conn = None
        try:
            conn = self._get_connection()
            source = conn.execute(
                """
                SELECT source.user_id, source.visibility, source.scope_path,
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
                WHERE source.tenant_id = ? AND source.source_id = ? AND source.state = 'active'
                  AND source.current_revision_id = head.source_revision_id
                  AND source.current_revision_id = batch.source_revision_id
                  AND source.user_id IS NOT NULL
                  AND (source.visibility = 'tenant' OR source.user_id = ?)
                """,
                (tenant_id, source_id, user_id),
            ).fetchone()
            if source is None:
                return GraphUnavailable()
            canonical_bytes = source["canonical_bytes"]
            if not isinstance(canonical_bytes, bytes):
                return GraphUnavailable()
            payload = json_loads(canonical_bytes)
            if not isinstance(payload, dict):
                return GraphUnavailable()
            payload["batch_bytes"] = len(canonical_bytes)
            batch = DerivedDocumentGraphBatch.model_validate(payload)
            if batch.batch_digest() != source["batch_digest"]:
                return GraphUnavailable()
            expected_visibility = "private" if source["visibility"] == "user" else "tenant"
            manifest_rows = conn.execute(
                """
                SELECT record_key, cell_id, content_hash
                FROM cell_source_revision_cells
                WHERE tenant_id = ? AND source_id = ? AND revision_id = ?
                """,
                (tenant_id, source_id, source["current_revision_id"]),
            ).fetchall()
            manifest = {
                (row["record_key"], row["cell_id"], row["content_hash"]) for row in manifest_rows
            }
            nodes = batch.nodes
            if len(nodes) != len(manifest) or any(
                node.tenant_id != tenant_id
                or str(node.source_id) != source_id
                or str(node.source_revision_id) != source["current_revision_id"]
                or str(node.scope_path) != source["scope_path"]
                or node.visibility != expected_visibility
                or sha256(node.content.encode("utf-8")).hexdigest() != node.content_hash
                or (node.record_key, str(node.manifest_cell_id), node.content_hash) not in manifest
                for node in nodes
            ):
                return GraphUnavailable()
            node_map_rows = conn.execute(
                """
                SELECT mapping.source_local_node_key, mapping.cell_id, mapping.content_hash,
                       cell.user_id, cell.source_id, cell.source_revision_id, cell.source_record_key,
                       cell.content_hash AS cell_content_hash, cell.scope_path, cell.visibility
                FROM graph_enrichment_batch_cells AS mapping
                JOIN cells AS cell ON cell.tenant_id = mapping.tenant_id AND cell.id = mapping.cell_id
                WHERE mapping.tenant_id = ? AND mapping.source_id = ?
                  AND mapping.source_revision_id = ?
                  AND mapping.batch_id = (
                      SELECT batch_id FROM graph_enrichment_heads
                      WHERE tenant_id = ? AND source_id = ?
                  )
                """,
                (tenant_id, source_id, source["current_revision_id"], tenant_id, source_id),
            ).fetchall()
            expected_nodes = {
                (node.source_local_node_key, str(node.cell_id), node.content_hash) for node in nodes
            }
            actual_nodes = {
                (row["source_local_node_key"], row["cell_id"], row["content_hash"])
                for row in node_map_rows
            }
            if actual_nodes != expected_nodes or any(
                row["source_id"] != source_id
                or row["source_revision_id"] != source["current_revision_id"]
                or row["source_record_key"]
                != next(
                    node.record_key
                    for node in nodes
                    if node.source_local_node_key == row["source_local_node_key"]
                )
                or row["user_id"] != source["user_id"]
                or row["scope_path"] != source["scope_path"]
                or row["visibility"] != expected_visibility
                or row["cell_content_hash"] != row["content_hash"]
                for row in node_map_rows
            ):
                return GraphUnavailable()
            edge_rows = conn.execute(
                """
                SELECT mapping.source_local_node_key, mapping.target_local_node_key, mapping.relation,
                       revision.source_cell_id, revision.target_cell_id, revision.relation AS revision_relation
                FROM graph_enrichment_batch_edges AS mapping
                JOIN cell_edge_revisions AS revision
                  ON revision.tenant_id = mapping.tenant_id AND revision.edge_id = mapping.edge_id
                 AND revision.revision_id = mapping.revision_id
                WHERE mapping.tenant_id = ? AND mapping.source_id = ?
                  AND mapping.source_revision_id = ?
                  AND mapping.batch_id = (
                      SELECT batch_id FROM graph_enrichment_heads
                      WHERE tenant_id = ? AND source_id = ?
                  )
                """,
                (tenant_id, source_id, source["current_revision_id"], tenant_id, source_id),
            ).fetchall()
            node_ids = {node.source_local_node_key: str(node.cell_id) for node in nodes}
            expected_edges = {
                (edge.source_local_node_key, edge.target_local_node_key, edge.relation.value)
                for edge in batch.edges
            }
            actual_edges = {
                (row["source_local_node_key"], row["target_local_node_key"], row["relation"])
                for row in edge_rows
            }
            if actual_edges != expected_edges or any(
                row["revision_relation"] != row["relation"]
                or row["source_cell_id"] != node_ids.get(row["source_local_node_key"])
                or row["target_cell_id"] != node_ids.get(row["target_local_node_key"])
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
        except Exception:
            return GraphUnavailable()
        finally:
            if conn is not None:
                conn.close()


__all__ = ["DocumentGraphReaderMixin"]

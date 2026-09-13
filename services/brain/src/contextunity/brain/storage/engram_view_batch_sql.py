"""Shared SQL predicates for current authorized Engram View parents."""

ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL = """
NOT EXISTS (
    SELECT 1 FROM engram_dependencies AS dependency
    WHERE dependency.tenant_id = engram.tenant_id
      AND dependency.engram_id = engram.engram_id
      AND dependency.revision = revision.revision
      AND (
        (dependency.dependency_kind = 'brain_cell' AND NOT EXISTS (
            SELECT 1 FROM cells AS checked_cell
            JOIN cell_sources AS checked_source
              ON checked_source.tenant_id = checked_cell.tenant_id
             AND checked_source.source_id = checked_cell.source_id
            JOIN cell_source_revisions AS checked_revision
              ON checked_revision.tenant_id = checked_source.tenant_id
             AND checked_revision.source_id = checked_source.source_id
             AND checked_revision.revision_id = checked_source.current_revision_id
            JOIN cell_source_revision_cells AS checked_manifest
              ON checked_manifest.tenant_id = checked_source.tenant_id
             AND checked_manifest.source_id = checked_source.source_id
             AND checked_manifest.revision_id = checked_source.current_revision_id
             AND checked_manifest.cell_id = checked_cell.id
             AND checked_manifest.record_key = checked_cell.source_record_key
             AND checked_manifest.content_hash = checked_cell.content_hash
            WHERE checked_cell.tenant_id = dependency.tenant_id
              AND checked_cell.id = dependency.dependency_id
              AND checked_source.state = 'active'
              AND checked_source.redaction_status = 'not_redacted'
              AND checked_source.visibility IN ('tenant', 'user')
              AND (
                checked_cell.user_id = checked_source.user_id
                OR (checked_cell.user_id IS NULL AND checked_source.user_id IS NULL)
              )
              AND checked_cell.visibility = CASE
                WHEN checked_source.visibility = 'user' THEN 'private' ELSE 'tenant'
              END
              AND (checked_source.user_id IS NULL OR checked_source.user_id = engram.owner_user_id)
              AND checked_cell.source_revision_id = checked_source.current_revision_id
              AND dependency.source_id = checked_cell.source_id
              AND dependency.source_revision_id = checked_cell.source_revision_id
              AND dependency.source_content_hash = checked_cell.content_hash
              AND dependency.source_manifest_hash = checked_revision.manifest_hash
        ))
        OR (dependency.dependency_kind = 'cell_edge_revision' AND NOT EXISTS (
            SELECT 1 FROM cell_edges AS checked_edge
            JOIN cell_edge_revisions AS checked_edge_revision
              ON checked_edge_revision.tenant_id = checked_edge.tenant_id
             AND checked_edge_revision.edge_id = checked_edge.edge_id
             AND checked_edge_revision.revision_id = checked_edge.current_revision_id
            WHERE checked_edge.tenant_id = dependency.tenant_id
              AND checked_edge.edge_id = dependency.dependency_id
              AND dependency.edge_revision_id = checked_edge_revision.revision_id
              AND dependency.content_hash = checked_edge_revision.content_hash
              AND dependency.source_cell_id = checked_edge_revision.source_cell_id
              AND dependency.target_cell_id = checked_edge_revision.target_cell_id
        ))
      )
)
"""


__all__ = ("ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL",)

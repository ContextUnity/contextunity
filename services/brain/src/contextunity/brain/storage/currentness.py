"""Single backend-parity SQL predicate for public BrainCell currentness."""

from __future__ import annotations

import re


def cell_currentness_sql(cell_alias: str) -> str:
    """Return the sole currentness predicate qualified by one fixed SQL alias."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cell_alias) is None:
        raise ValueError("Cell currentness requires a SQL identifier alias")
    return f"""(
    (
        {cell_alias}.source_id IS NULL
        AND {cell_alias}.source_revision_id IS NULL
        AND {cell_alias}.source_record_key IS NULL
    )
    OR EXISTS (
        SELECT 1
        FROM cell_sources AS current_source
        JOIN cell_source_revision_cells AS current_manifest
          ON current_manifest.tenant_id = current_source.tenant_id
          AND current_manifest.source_id = current_source.source_id
          AND current_manifest.revision_id = current_source.current_revision_id
          AND current_manifest.cell_id = {cell_alias}.id
          AND current_manifest.record_key = {cell_alias}.source_record_key
          AND current_manifest.content_hash = {cell_alias}.content_hash
        WHERE current_source.tenant_id = {cell_alias}.tenant_id
          AND current_source.source_id = {cell_alias}.source_id
          AND current_source.state = 'active'
          AND current_source.current_revision_id = {cell_alias}.source_revision_id
    )
)"""


CELL_CURRENTNESS_SQL = cell_currentness_sql("cells")

__all__ = ["CELL_CURRENTNESS_SQL", "cell_currentness_sql"]

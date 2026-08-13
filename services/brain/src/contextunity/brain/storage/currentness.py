"""Single backend-parity SQL predicate for public BrainCell currentness."""

from __future__ import annotations

import re
from typing import Final

CELL_CURRENTNESS_SQL: Final = """(
    (
        cells.source_id IS NULL
        AND cells.source_revision_id IS NULL
        AND cells.source_record_key IS NULL
        AND NOT EXISTS (
            SELECT 1
            FROM graph_enrichment_batch_cells AS graph_cell
            WHERE graph_cell.tenant_id = cells.tenant_id
              AND graph_cell.cell_id = cells.id
        )
    )
    OR EXISTS (
        SELECT 1
        FROM cell_sources AS current_source
        JOIN cell_source_revision_cells AS current_manifest
          ON current_manifest.tenant_id = current_source.tenant_id
          AND current_manifest.source_id = current_source.source_id
          AND current_manifest.revision_id = current_source.current_revision_id
          AND current_manifest.cell_id = cells.id
          AND current_manifest.record_key = cells.source_record_key
          AND current_manifest.content_hash = cells.content_hash
        WHERE current_source.tenant_id = cells.tenant_id
          AND current_source.source_id = cells.source_id
          AND current_source.state = 'active'
          AND current_source.current_revision_id = cells.source_revision_id
    )
)"""


def cell_currentness_sql(cell_alias: str) -> str:
    """Return the sole currentness predicate qualified by one fixed SQL alias."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cell_alias) is None:
        raise ValueError("Cell currentness requires a SQL identifier alias")
    if cell_alias == "cells":
        return CELL_CURRENTNESS_SQL
    return CELL_CURRENTNESS_SQL.replace("cells.", f"{cell_alias}.")


__all__ = ["CELL_CURRENTNESS_SQL", "cell_currentness_sql"]

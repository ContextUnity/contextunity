"""Stable SQLite schema facade."""

from ._schema_constants import SCHEMA_VERSION
from ._schema_ddl import build_core_ddl, build_vector_ddl
from ._schema_graph_enrichment import ensure_cell_edge_traversal_indexes
from ._schema_source_lifecycle import (
    ensure_cell_source_lifecycle_cells,
    reject_legacy_documentation_for_clean_start,
)

__all__ = (
    "SCHEMA_VERSION",
    "build_core_ddl",
    "build_vector_ddl",
    "ensure_cell_edge_traversal_indexes",
    "ensure_cell_source_lifecycle_cells",
    "reject_legacy_documentation_for_clean_start",
)

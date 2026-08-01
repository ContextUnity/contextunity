"""Offline reconciliation of legacy composite graph rows into CellEdges.

This module is deliberately not imported by runtime stores.  Operators run it
before the CellEdge cutover; it writes a complete backup plus a bounded public
report, then replaces the old composite table in one database transaction.
"""

from contextunity.brain.storage._cell_edge_migration_common import (
    CanonicalCellEdge,
    LegacyCellEdge,
    MigrationDecision,
    legacy_row_digest,
    migration_report,
    reconcile_legacy_edges,
    write_json_artifact,
)
from contextunity.brain.storage._cell_edge_migration_postgres import (
    migrate_postgres_legacy_cell_edges,
)
from contextunity.brain.storage._cell_edge_migration_sqlite import (
    migrate_sqlite_legacy_cell_edges,
)

__all__ = [
    "CanonicalCellEdge",
    "LegacyCellEdge",
    "MigrationDecision",
    "legacy_row_digest",
    "migrate_postgres_legacy_cell_edges",
    "migrate_sqlite_legacy_cell_edges",
    "migration_report",
    "reconcile_legacy_edges",
    "write_json_artifact",
]

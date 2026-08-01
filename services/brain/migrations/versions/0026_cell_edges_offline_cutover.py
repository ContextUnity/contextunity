"""Refuse legacy graph rows until the audited offline CellEdge cutover runs.

Revision ID: 0026_cell_edges_offline_cutover
Revises: 0025_documentation_cell_kind

The CellEdge cutover is intentionally an offline operator procedure:
it creates a bounded backup/report artifact, canonicalizes only deterministic
rows, and rejects all remaining rows before this revision is applied.  Alembic
must therefore fail closed instead of retaining a legacy backup table in the
runtime schema.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision = "0026_cell_edges_offline_cutover"
down_revision = "0025_documentation_cell_kind"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEGACY_GUARD = """
DO $$
BEGIN
    IF to_regclass(format('%I.%I', current_schema(), 'cell_edges')) IS NOT NULL
       AND NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'cell_edges'
              AND column_name = 'edge_id'
       ) THEN
        RAISE EXCEPTION
            'legacy cell_edges requires the offline CellEdge migration; runtime bootstrap does not retain or rename legacy graph data';
    END IF;
END
$$;
"""


def upgrade() -> None:
    """Fail closed when an operator skipped the offline CellEdge migration."""
    op.execute(_LEGACY_GUARD)


def downgrade() -> None:
    """Canonical CellEdge state is intentionally not reverted to legacy rows."""
    return None

"""Cut over Cell provenance from legacy source_id to source_ref.

Revision ID: 0029_cell_source_ref_cutover
Revises: 0027_udb_cell_edge_mutation
"""

from __future__ import annotations

from alembic import op

revision = "0029_cell_source_ref_cutover"
down_revision = "0027_udb_cell_edge_mutation"
branch_labels = None
depends_on = None


def _cutover_cell_source_ref() -> str:
    """Move legacy Cell provenance into the sole canonical column."""
    return """
        DO $$
        BEGIN
            IF to_regclass(format('%I.%I', current_schema(), 'cells')) IS NOT NULL
               AND EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'cells'
                      AND column_name = 'source_id'
               ) THEN
                ALTER TABLE cells ADD COLUMN IF NOT EXISTS source_ref TEXT NULL;
                IF EXISTS (
                    SELECT 1 FROM cells
                    WHERE source_id IS NOT NULL
                      AND source_ref IS NOT NULL
                      AND source_id <> source_ref
                ) THEN
                    RAISE EXCEPTION
                        'conflicting source provenance blocks source_ref cutover';
                END IF;
                UPDATE cells
                SET source_ref = source_id
                WHERE source_ref IS NULL AND source_id IS NOT NULL;
                DROP INDEX IF EXISTS cells_source_id_idx;
                DROP INDEX IF EXISTS knowledge_nodes_source_id_idx;
                ALTER TABLE cells DROP COLUMN source_id;
            END IF;
        END
        $$;
    """


def upgrade() -> None:
    """Apply the irreversible canonical Cell provenance cutover."""
    op.execute(_cutover_cell_source_ref())


def downgrade() -> None:
    """Reject reintroduction of the removed compatibility column."""
    raise RuntimeError("Cell source_ref cutover is irreversible")

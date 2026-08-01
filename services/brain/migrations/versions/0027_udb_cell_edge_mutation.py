"""Allow canonical CellEdge rejection occurrences in UDB.

Revision ID: 0027_udb_cell_edge_mutation
Revises: 0026_cell_edges_offline_cutover
"""

from __future__ import annotations

from alembic import op

revision = "0027_udb_cell_edge_mutation"
down_revision = "0026_cell_edges_offline_cutover"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Extend the closed UDB operation vocabulary without rewriting rows."""
    op.execute("ALTER TABLE debug_cases DROP CONSTRAINT IF EXISTS debug_cases_operation_kind_check")
    op.execute(
        "ALTER TABLE debug_cases ADD CONSTRAINT debug_cases_operation_kind_check "
        "CHECK (operation_kind IN ("
        "'brain_search','brain_read','auto_extract','secure_node','synapse_record',"
        "'memory_synthesis','embedding_enrichment','model_invocation','tool_invocation',"
        "'cell_edge_mutation'"
        "))"
    )


def downgrade() -> None:
    """Refuse to discard any CellEdge UDB occurrences during downgrade."""
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM debug_cases WHERE operation_kind = 'cell_edge_mutation') THEN "
        "RAISE EXCEPTION 'cannot remove cell_edge_mutation UDB vocabulary while rows exist'; "
        "END IF; END $$"
    )
    op.execute("ALTER TABLE debug_cases DROP CONSTRAINT IF EXISTS debug_cases_operation_kind_check")
    op.execute(
        "ALTER TABLE debug_cases ADD CONSTRAINT debug_cases_operation_kind_check "
        "CHECK (operation_kind IN ("
        "'brain_search','brain_read','auto_extract','secure_node','synapse_record',"
        "'memory_synthesis','embedding_enrichment','model_invocation','tool_invocation'"
        "))"
    )

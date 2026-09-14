"""Add the Brain-owned consolidation run ledger.

Revision ID: 0002_consolidation_run_ledger
Revises: 0001_brain_v1_baseline
"""

from __future__ import annotations

from alembic import op

revision = "0002_consolidation_run_ledger"
down_revision = "0001_brain_v1_baseline"
branch_labels = None
depends_on = None

_RUN_LEDGER_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS consolidation_runs (
        run_id UUID PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        owner_user_id TEXT NOT NULL,
        project_id TEXT NOT NULL,
        operation_id UUID NOT NULL,
        request_digest CHAR(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
        status TEXT NOT NULL CHECK (status IN (
            'gate_off','planned','dispatch_pending','running','no_change',
            'review_required','failed','committed','projection_failed'
        )),
        request_json JSONB NOT NULL,
        run_json JSONB NOT NULL,
        UNIQUE (tenant_id, owner_user_id, project_id, operation_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_consolidation_runs_owner "
    "ON consolidation_runs (tenant_id, owner_user_id, project_id, run_id)",
)

_RUN_LEDGER_RLS = (
    "ALTER TABLE IF EXISTS consolidation_runs ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS consolidation_runs FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS consolidation_runs_tenant_isolation ON consolidation_runs;",
    "CREATE POLICY consolidation_runs_tenant_isolation ON consolidation_runs "
    "USING (tenant_id = current_setting('app.current_tenant', true) "
    "OR current_setting('app.current_tenant', true) = '*') "
    "WITH CHECK (tenant_id = current_setting('app.current_tenant', true) "
    "OR current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON consolidation_runs TO brain_app;",
    "GRANT ALL ON consolidation_runs TO brain_admin;",
)


def upgrade() -> None:
    """Install the tenant-isolated run ledger after the v1 baseline."""
    for statement in _RUN_LEDGER_SCHEMA:
        op.execute(statement)
    for statement in _RUN_LEDGER_RLS:
        op.execute(statement)


def downgrade() -> None:
    """Remove the ledger only through an explicit Alembic downgrade."""
    op.execute("DROP TABLE IF EXISTS consolidation_runs")

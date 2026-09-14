"""Add immutable Brain-owned consolidation evidence snapshots.

Revision ID: 0003_consolidation_evidence_snapshots
Revises: 0002_consolidation_run_ledger
"""

from __future__ import annotations

from alembic import op

revision = "0003_consolidation_evidence_snapshots"
down_revision = "0002_consolidation_run_ledger"
branch_labels = None
depends_on = None

_SNAPSHOT_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS consolidation_evidence_snapshots (
        run_id UUID PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        owner_user_id TEXT NOT NULL,
        project_id TEXT NOT NULL,
        request_digest CHAR(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
        snapshot_id UUID NOT NULL UNIQUE,
        snapshot_json JSONB NOT NULL CHECK (jsonb_typeof(snapshot_json) = 'object'),
        CONSTRAINT consolidation_evidence_snapshots_parent_identity_fkey FOREIGN KEY (
            run_id, tenant_id, owner_user_id, project_id, request_digest
        ) REFERENCES consolidation_runs (
            run_id, tenant_id, owner_user_id, project_id, request_digest
        ) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_consolidation_snapshots_owner "
    "ON consolidation_evidence_snapshots (tenant_id, owner_user_id, project_id, run_id)",
)

_SNAPSHOT_RLS = (
    "ALTER TABLE IF EXISTS consolidation_evidence_snapshots ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS consolidation_evidence_snapshots FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS consolidation_evidence_snapshots_tenant_read "
    "ON consolidation_evidence_snapshots;",
    "DROP POLICY IF EXISTS consolidation_evidence_snapshots_tenant_insert "
    "ON consolidation_evidence_snapshots;",
    "CREATE POLICY consolidation_evidence_snapshots_tenant_read "
    "ON consolidation_evidence_snapshots FOR SELECT "
    "USING (tenant_id = current_setting('app.current_tenant', true) "
    "OR current_setting('app.current_tenant', true) = '*');",
    "CREATE POLICY consolidation_evidence_snapshots_tenant_insert "
    "ON consolidation_evidence_snapshots FOR INSERT "
    "WITH CHECK (tenant_id = current_setting('app.current_tenant', true) "
    "OR current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT ON consolidation_evidence_snapshots TO brain_app;",
    "GRANT ALL ON consolidation_evidence_snapshots TO brain_admin;",
)


def upgrade() -> None:
    """Install owner-fenced append-only snapshots after the run ledger."""
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'consolidation_runs_snapshot_parent_identity_key'
                  AND conrelid = 'consolidation_runs'::regclass
            ) THEN
                ALTER TABLE consolidation_runs
                ADD CONSTRAINT consolidation_runs_snapshot_parent_identity_key UNIQUE (
                    run_id, tenant_id, owner_user_id, project_id, request_digest
                );
            END IF;
        END
        $$;
        """
    )
    for statement in _SNAPSHOT_SCHEMA:
        op.execute(statement)
    for statement in _SNAPSHOT_RLS:
        op.execute(statement)


def downgrade() -> None:
    """Remove snapshots only through an explicit Alembic downgrade."""
    op.execute("DROP TABLE IF EXISTS consolidation_evidence_snapshots")

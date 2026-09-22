"""Add private durable dispatch leases to consolidation runs.

Revision ID: 0004_consolidation_dispatch_claims
Revises: 0003_consolidation_evidence_snapshots
"""

from __future__ import annotations

from alembic import op

revision = "0004_consolidation_dispatch_claims"
down_revision = "0003_consolidation_evidence_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Install the private lease needed to suppress concurrent dispatches."""
    op.execute("ALTER TABLE consolidation_runs ADD COLUMN IF NOT EXISTS dispatch_claim_id UUID")
    op.execute(
        "ALTER TABLE consolidation_runs ADD COLUMN IF NOT EXISTS dispatch_claim_expires_at TIMESTAMPTZ"
    )
    op.execute(
        "ALTER TABLE consolidation_runs ADD CONSTRAINT "
        "consolidation_runs_dispatch_claim_pair_check CHECK "
        "((dispatch_claim_id IS NULL) = (dispatch_claim_expires_at IS NULL))"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_consolidation_runs_dispatch_claim "
        "ON consolidation_runs (dispatch_claim_expires_at) WHERE dispatch_claim_id IS NOT NULL"
    )


def downgrade() -> None:
    """Remove the private dispatch lease on an explicit Alembic rollback."""
    op.execute("DROP INDEX IF EXISTS idx_consolidation_runs_dispatch_claim")
    op.execute("ALTER TABLE consolidation_runs DROP COLUMN IF EXISTS dispatch_claim_expires_at")
    op.execute("ALTER TABLE consolidation_runs DROP COLUMN IF EXISTS dispatch_claim_id")

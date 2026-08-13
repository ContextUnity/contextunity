"""Add revision-bound graph-enrichment job and lease state.

Revision ID: 0032_graph_enrichment_jobs
Revises: 0031_cell_source_lifecycle
"""

from __future__ import annotations

from alembic import op

revision = "0032_graph_enrichment_jobs"
down_revision = "0031_cell_source_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the tenant-scoped graph-enrichment ledger and RLS policy."""
    op.execute(
        """
        CREATE TABLE graph_enrichment_jobs (
            job_id UUID PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id UUID NOT NULL,
            operation_id UUID NOT NULL,
            semantic_digest TEXT NOT NULL CHECK (semantic_digest ~ '^[0-9a-f]{64}$'),
            extractor_id TEXT NOT NULL CHECK (length(extractor_id) BETWEEN 1 AND 128),
            model_profile_id TEXT NOT NULL CHECK (length(model_profile_id) BETWEEN 1 AND 128),
            policy_digest TEXT NOT NULL CHECK (policy_digest ~ '^[0-9a-f]{64}$'),
            retry_limit INTEGER NOT NULL CHECK (retry_limit BETWEEN 0 AND 3),
            state TEXT NOT NULL CHECK (
                state IN ('queued','leased','extracting','publishable','retryable','stale','failed')
            ),
            attempt INTEGER NOT NULL DEFAULT 0 CHECK (attempt BETWEEN 0 AND 4),
            lease_epoch BIGINT NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
            claimant_id TEXT NULL CHECK (
                claimant_id IS NULL OR length(claimant_id) BETWEEN 1 AND 256
            ),
            lease_expires_at TIMESTAMPTZ NULL,
            error_code TEXT NULL CHECK (
                error_code IS NULL OR length(error_code) BETWEEN 1 AND 128
            ),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (tenant_id, source_id, source_revision_id, job_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                ON DELETE RESTRICT,
            CHECK (
                (state IN ('leased','extracting','publishable')
                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > 0)
                OR
                (state NOT IN ('leased','extracting','publishable')
                 AND claimant_id IS NULL AND lease_expires_at IS NULL)
            ),
            CHECK (state NOT IN ('stale','failed') OR error_code IS NOT NULL)
        );
        CREATE INDEX graph_enrichment_jobs_claim_idx
            ON graph_enrichment_jobs (tenant_id, state, lease_expires_at, created_at);
        CREATE UNIQUE INDEX graph_enrichment_jobs_source_revision_uq
            ON graph_enrichment_jobs (tenant_id, source_id, source_revision_id);
        ALTER TABLE graph_enrichment_jobs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_jobs FORCE ROW LEVEL SECURITY;
        CREATE POLICY graph_enrichment_jobs_tenant_isolation ON graph_enrichment_jobs
        USING (
            tenant_id = current_setting('app.current_tenant', true)
            OR current_setting('app.current_tenant', true) = '*'
        )
        WITH CHECK (
            tenant_id = current_setting('app.current_tenant', true)
            OR current_setting('app.current_tenant', true) = '*'
        );
        DO $$
        DECLARE
            unexpected_role TEXT;
        BEGIN
            REVOKE ALL ON graph_enrichment_jobs FROM PUBLIC;
            FOR unexpected_role IN
                SELECT role.rolname
                FROM pg_class AS table_class
                CROSS JOIN LATERAL aclexplode(table_class.relacl) AS privilege
                JOIN pg_roles AS role ON role.oid = privilege.grantee
                WHERE table_class.oid = 'graph_enrichment_jobs'::regclass
                  AND role.rolname NOT IN ('brain_app', 'brain_admin')
                GROUP BY role.rolname
            LOOP
                EXECUTE format('REVOKE ALL ON graph_enrichment_jobs FROM %I', unexpected_role);
            END LOOP;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                REVOKE ALL ON graph_enrichment_jobs FROM brain_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON graph_enrichment_jobs TO brain_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN
                REVOKE ALL ON graph_enrichment_jobs FROM brain_admin;
                GRANT ALL ON graph_enrichment_jobs TO brain_admin;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    """Reject rollback while any durable graph job evidence exists."""
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM graph_enrichment_jobs) THEN
                RAISE EXCEPTION
                    'cannot downgrade graph enrichment jobs while durable job evidence exists';
            END IF;
        END $$;
        DROP TABLE graph_enrichment_jobs;
        """
    )

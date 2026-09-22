"""PostgreSQL DDL for Brain-owned resumable consolidation run ledgers."""

from __future__ import annotations


def consolidation_run_schema() -> tuple[str, ...]:
    """Return the owner-bound run-ledger table and its authorized lookup index."""
    return (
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
            dispatch_claim_id UUID,
            dispatch_claim_expires_at TIMESTAMPTZ,
            CONSTRAINT consolidation_runs_dispatch_claim_pair_check CHECK (
                (dispatch_claim_id IS NULL) = (dispatch_claim_expires_at IS NULL)
            ),
            UNIQUE (tenant_id, owner_user_id, project_id, operation_id),
            CONSTRAINT consolidation_runs_snapshot_parent_identity_key UNIQUE (
                run_id, tenant_id, owner_user_id, project_id, request_digest
            )
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_consolidation_runs_owner ON consolidation_runs (tenant_id, owner_user_id, project_id, run_id)",
        "CREATE INDEX IF NOT EXISTS idx_consolidation_runs_dispatch_claim ON consolidation_runs (dispatch_claim_expires_at) WHERE dispatch_claim_id IS NOT NULL",
    )


def consolidation_snapshot_schema() -> tuple[str, ...]:
    """Return the immutable owner-bound evidence snapshot table and lookup index."""
    return (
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
        "CREATE INDEX IF NOT EXISTS idx_consolidation_snapshots_owner ON consolidation_evidence_snapshots (tenant_id, owner_user_id, project_id, run_id)",
    )


def consolidation_schema() -> tuple[str, ...]:
    """Return the complete current consolidation persistence catalog."""
    return consolidation_run_schema() + consolidation_snapshot_schema()


__all__ = (
    "consolidation_run_schema",
    "consolidation_schema",
    "consolidation_snapshot_schema",
)

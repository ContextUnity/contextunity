"""SQLite catalog entries for Brain-owned consolidation run ledgers."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3


def consolidation_catalog_statements() -> tuple[str, ...]:
    """Return idempotent owner-bound run-ledger DDL."""
    return (
        """
        CREATE TABLE IF NOT EXISTS consolidation_runs (
            run_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            request_digest TEXT NOT NULL CHECK (length(request_digest) = 64),
            status TEXT NOT NULL CHECK (status IN (
                'gate_off','planned','dispatch_pending','running','no_change',
                'review_required','failed','committed','projection_failed'
            )),
            request_json TEXT NOT NULL,
            run_json TEXT NOT NULL,
            dispatch_claim_id TEXT,
            dispatch_claim_expires_at INTEGER,
            UNIQUE (tenant_id, owner_user_id, project_id, operation_id),
            CONSTRAINT consolidation_runs_snapshot_parent_identity_key UNIQUE (
                run_id, tenant_id, owner_user_id, project_id, request_digest
            )
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_consolidation_runs_owner ON consolidation_runs (tenant_id, owner_user_id, project_id, run_id)",
        """
        CREATE TABLE IF NOT EXISTS consolidation_evidence_snapshots (
            run_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            request_digest TEXT NOT NULL CHECK (length(request_digest) = 64),
            snapshot_id TEXT NOT NULL UNIQUE,
            snapshot_json TEXT NOT NULL CHECK (json_valid(snapshot_json) AND json_type(snapshot_json) = 'object'),
            FOREIGN KEY (
                run_id, tenant_id, owner_user_id, project_id, request_digest
            ) REFERENCES consolidation_runs (
                run_id, tenant_id, owner_user_id, project_id, request_digest
            ) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_consolidation_snapshots_owner ON consolidation_evidence_snapshots (tenant_id, owner_user_id, project_id, run_id)",
        """
        CREATE TRIGGER IF NOT EXISTS consolidation_evidence_snapshots_no_update
        BEFORE UPDATE ON consolidation_evidence_snapshots
        BEGIN
            SELECT RAISE(ABORT, 'consolidation evidence snapshots are append-only');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS consolidation_evidence_snapshots_no_delete
        BEFORE DELETE ON consolidation_evidence_snapshots
        BEGIN
            SELECT RAISE(ABORT, 'consolidation evidence snapshots are append-only');
        END
        """,
    )


def ensure_consolidation_dispatch_claim_columns(db: sqlite3.Connection) -> None:
    """Add the private dispatch lease fields to a pre-lease SQLite ledger."""
    columns = {
        str(row[1]) for row in db.execute("PRAGMA table_info(consolidation_runs)").fetchall()
    }
    for name, definition in (
        ("dispatch_claim_id", "TEXT"),
        ("dispatch_claim_expires_at", "INTEGER"),
    ):
        if name not in columns:
            db.execute(f"ALTER TABLE consolidation_runs ADD COLUMN {name} {definition}")


__all__ = ("consolidation_catalog_statements", "ensure_consolidation_dispatch_claim_columns")

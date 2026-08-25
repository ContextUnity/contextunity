"""Frozen canonical forge-jobs/v1 SQLite schema for compatibility tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

FROZEN_FORGE_JOBS_V1_DDL = """
CREATE TABLE IF NOT EXISTS forge_jobs (
    job_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    resource_key TEXT NOT NULL,
    resource_key_hash TEXT NOT NULL,
    revision TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    admission_seq INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL CHECK(
        state IN ('queued','running','succeeded','failed','superseded','canceled')
    ),
    payload_json TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL,
    lease_epoch INTEGER NOT NULL DEFAULT 0,
    lease_owner TEXT,
    lease_expires_at REAL,
    result_code TEXT,
    error_code TEXT,
    plan_digest TEXT,
    items_total INTEGER NOT NULL DEFAULT 0,
    items_completed INTEGER NOT NULL DEFAULT 0,
    items_failed INTEGER NOT NULL DEFAULT 0,
    ready_at REAL NOT NULL DEFAULT 0,
    first_requested_at REAL NOT NULL DEFAULT 0,
    last_requested_at REAL NOT NULL DEFAULT 0,
    successor_job_id TEXT NULL REFERENCES forge_jobs(job_id),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, kind, resource_key, sequence)
);
CREATE UNIQUE INDEX IF NOT EXISTS forge_jobs_admission
ON forge_jobs(workspace_id, admission_seq);
CREATE INDEX IF NOT EXISTS forge_jobs_claim
ON forge_jobs(workspace_id, state, ready_at, admission_seq);
CREATE INDEX IF NOT EXISTS forge_jobs_resource
ON forge_jobs(workspace_id, kind, resource_key, state, sequence);

CREATE TABLE IF NOT EXISTS forge_job_events (
    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES forge_jobs(job_id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    state TEXT NOT NULL,
    resource_key_hash TEXT NOT NULL,
    timestamp REAL NOT NULL,
    result_code TEXT,
    error_code TEXT
);
CREATE INDEX IF NOT EXISTS forge_job_events_job
ON forge_job_events(job_id, event_seq);

CREATE TABLE IF NOT EXISTS forge_job_subscriptions (
    subscription_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    consumer_key_hash TEXT NOT NULL,
    job_id TEXT NOT NULL REFERENCES forge_jobs(job_id) ON DELETE CASCADE,
    cursor INTEGER NOT NULL DEFAULT 0,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, consumer_key_hash, job_id)
);
CREATE INDEX IF NOT EXISTS forge_job_subscriptions_expiry
ON forge_job_subscriptions(expires_at);

CREATE TABLE IF NOT EXISTS forge_document_lifecycle_receipts (
    operation_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    document_key TEXT NOT NULL,
    input_revision TEXT NOT NULL,
    expected_revision_id TEXT NULL,
    source_id TEXT NOT NULL,
    revision_id TEXT NOT NULL,
    previous_revision_id TEXT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('created','replaced','reactivated','deleted')),
    state TEXT NOT NULL CHECK(state IN ('active','deleted')),
    receipt_sequence INTEGER NOT NULL,
    operation TEXT NOT NULL CHECK(operation IN ('create','replace','reactivate','delete')),
    accepted_at REAL NOT NULL,
    UNIQUE(workspace_id, operation_id),
    UNIQUE(workspace_id, document_key, revision_id),
    UNIQUE(workspace_id, receipt_sequence)
);
CREATE INDEX IF NOT EXISTS forge_document_lifecycle_receipts_newest
ON forge_document_lifecycle_receipts(workspace_id, document_key, receipt_sequence DESC);

PRAGMA user_version=1;
"""


def create_frozen_forge_jobs_v1_database(database: Path) -> None:
    """Materialize the independently frozen v1 schema with repository-safe permissions."""
    with sqlite3.connect(database) as connection:
        connection.executescript(FROZEN_FORGE_JOBS_V1_DDL)
    database.chmod(0o600)


__all__ = ["create_frozen_forge_jobs_v1_database"]

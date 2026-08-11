# pyright: reportPrivateUsage=false, reportUnusedFunction=false
"""Shared schema, bounds, and validators for Forge maintenance jobs."""

from __future__ import annotations

import hashlib
import sqlite3
import uuid

from .contracts import JobState
from .errors import ForgeJobConflictError, ForgeJobInvalidArgumentError, ForgeJobStorageError

MAX_ACTIVE_JOBS = 256
MAX_TERMINAL_JOBS = 1024
MAX_EVENTS = 4096
MAX_SUBSCRIPTIONS = 256
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_PROGRESS_ITEMS = 5_000
MAX_TEXT_CHARS = 512
MAX_CONSUMER_KEY_CHARS = 128
MAX_EVENT_LIMIT = 100
MAX_LEASE_SECONDS = 300.0
MAX_SUBSCRIPTION_SECONDS = 3600.0

_SCHEMA_VERSION = 5
_OWNED_TABLES: set[str] = {
    "forge_jobs",
    "forge_job_events",
    "forge_job_subscriptions",
    "forge_document_lifecycle_receipts",
}
_SCHEMA = """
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
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, kind, resource_key, sequence)
);
CREATE UNIQUE INDEX IF NOT EXISTS forge_jobs_admission
ON forge_jobs(workspace_id, admission_seq);
CREATE INDEX IF NOT EXISTS forge_jobs_claim
ON forge_jobs(workspace_id, state, admission_seq);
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
PRAGMA user_version=5;
"""

_EXPECTED_COLUMNS = {
    "forge_jobs": {
        "job_id",
        "workspace_id",
        "kind",
        "resource_key",
        "resource_key_hash",
        "revision",
        "sequence",
        "admission_seq",
        "state",
        "payload_json",
        "attempt",
        "max_attempts",
        "lease_epoch",
        "lease_owner",
        "lease_expires_at",
        "result_code",
        "error_code",
        "plan_digest",
        "items_total",
        "items_completed",
        "items_failed",
        "created_at",
        "updated_at",
    },
    "forge_job_events": {
        "event_seq",
        "job_id",
        "workspace_id",
        "kind",
        "state",
        "resource_key_hash",
        "timestamp",
        "result_code",
        "error_code",
    },
    "forge_job_subscriptions": {
        "subscription_id",
        "workspace_id",
        "consumer_key_hash",
        "job_id",
        "cursor",
        "expires_at",
        "created_at",
        "updated_at",
    },
    "forge_document_lifecycle_receipts": {
        "operation_id",
        "workspace_id",
        "job_id",
        "document_key",
        "input_revision",
        "expected_revision_id",
        "source_id",
        "revision_id",
        "previous_revision_id",
        "outcome",
        "state",
        "receipt_sequence",
        "operation",
        "accepted_at",
    },
}


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}


def _column_shape(
    connection: sqlite3.Connection,
    table: str,
) -> dict[str, tuple[str, int, object, int]]:
    return {
        str(row[1]): (str(row[2]).upper(), int(row[3]), row[4], int(row[5]))
        for row in connection.execute(f"PRAGMA table_info({table})")
    }


def _index_shape(
    connection: sqlite3.Connection,
    table: str,
) -> set[tuple[str, bool, tuple[str, ...]]]:
    shape: set[tuple[str, bool, tuple[str, ...]]] = set()
    for row in connection.execute(f"PRAGMA index_list({table})"):
        name = str(row[1])
        shape.add(
            (
                "<auto>" if name.startswith("sqlite_autoindex") else name,
                bool(row[2]),
                tuple(
                    str(column[2]) for column in connection.execute(f"PRAGMA index_info({name})")
                ),
            )
        )
    return shape


def _validate_schema(connection: sqlite3.Connection) -> None:
    tables = {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        if row[0] != "sqlite_sequence"
    }
    if tables != _OWNED_TABLES:
        raise ForgeJobStorageError("Unexpected Forge job database schema")
    with sqlite3.connect(":memory:") as expected_connection:
        expected_connection.executescript(_SCHEMA)
        for table, expected in _EXPECTED_COLUMNS.items():
            if _columns(connection, table) != expected or _column_shape(
                connection, table
            ) != _column_shape(expected_connection, table):
                raise ForgeJobStorageError("Incomplete Forge job database schema")
        for table in _OWNED_TABLES:
            if _index_shape(connection, table) != _index_shape(expected_connection, table):
                raise ForgeJobStorageError("Incomplete Forge job database indexes")
    event_fks = {
        (str(row[2]), str(row[3]), str(row[4]), str(row[6]).upper())
        for row in connection.execute("PRAGMA foreign_key_list(forge_job_events)")
    }
    subscription_fks = {
        (str(row[2]), str(row[3]), str(row[4]), str(row[6]).upper())
        for row in connection.execute("PRAGMA foreign_key_list(forge_job_subscriptions)")
    }
    expected_fk = {("forge_jobs", "job_id", "job_id", "CASCADE")}
    if event_fks != expected_fk or subscription_fks != expected_fk:
        raise ForgeJobStorageError("Incomplete Forge job database foreign keys")
    jobs_sql_row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='forge_jobs'"
    ).fetchone()
    jobs_sql = "".join(str(jobs_sql_row[0] if jobs_sql_row else "").split()).lower()
    state_constraint = (
        "check(statein('queued','running','succeeded','failed','superseded','canceled'))"
    )
    if state_constraint not in jobs_sql:
        raise ForgeJobStorageError("Incomplete Forge job state constraint")
    trigger_count = connection.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' "
        "AND tbl_name IN ('forge_jobs','forge_job_events','forge_job_subscriptions')"
    ).fetchone()[0]
    if trigger_count:
        raise ForgeJobStorageError("Unexpected Forge job database triggers")


def _uuid(value: str, *, label: str) -> str:
    if len(value) != 36:
        raise ForgeJobInvalidArgumentError(f"Invalid {label}")
    try:
        return str(uuid.UUID(value))
    except ValueError as error:
        raise ForgeJobInvalidArgumentError(f"Invalid {label}") from error


def validate_text(value: str, *, label: str, maximum: int = MAX_TEXT_CHARS) -> str:
    if not value or len(value) > maximum or "\x00" in value:
        raise ForgeJobInvalidArgumentError(f"Invalid {label}")
    return value


def _resource_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def _job_state(value: object) -> JobState:
    if value == "queued":
        return "queued"
    if value == "running":
        return "running"
    if value == "succeeded":
        return "succeeded"
    if value == "failed":
        return "failed"
    if value == "superseded":
        return "superseded"
    if value == "canceled":
        return "canceled"
    raise ForgeJobConflictError("Persisted Forge job state is invalid")

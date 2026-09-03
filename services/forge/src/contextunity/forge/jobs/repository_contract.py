# pyright: reportPrivateUsage=false, reportUnusedFunction=false
"""Shared schema, bounds, and validators for Forge maintenance jobs."""

from __future__ import annotations

import hashlib
import math
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass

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

FORGE_JOBS_SCHEMA = "forge-jobs/v1"
FORGE_JOBS_CLAIM_LEASE_PROTOCOL = "v1"

_SCHEMA_VERSION = 1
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
        "ready_at",
        "first_requested_at",
        "last_requested_at",
        "successor_job_id",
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


@dataclass(frozen=True, slots=True)
class EnqueuePolicy:
    """Durable admission timing for one explicitly scheduled job request."""

    quiet_delay_seconds: float = 0.0
    max_delay_seconds: float = 0.0
    bypass_debounce: bool = False
    recovery_continuation: bool = False

    @classmethod
    def for_recovery_continuation(cls) -> EnqueuePolicy:
        """Make an active job's recovery successor immediately claimable."""
        return cls(recovery_continuation=True)

    @property
    def immediately_eligible(self) -> bool:
        return self.bypass_debounce or self.recovery_continuation

    def validate(self) -> None:
        quiet = self.quiet_delay_seconds
        maximum = self.max_delay_seconds
        if (
            not math.isfinite(quiet)
            or not math.isfinite(maximum)
            or quiet < 0.0
            or maximum < quiet
            or maximum > 30.0
            or (self.bypass_debounce and self.recovery_continuation)
        ):
            raise ForgeJobInvalidArgumentError("Invalid Forge job enqueue policy")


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


def _normalized_sql(value: object) -> str:
    return "".join(str(value or "").split()).lower()


def _schema_objects(
    connection: sqlite3.Connection,
) -> dict[tuple[str, str], tuple[str, str]]:
    return {
        (str(row[0]), str(row[1])): (str(row[2]), _normalized_sql(row[3]))
        for row in connection.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        )
    }


def _foreign_key_shape(
    connection: sqlite3.Connection,
    table: str,
) -> set[tuple[str, str, str, str, str]]:
    return {
        (
            str(row[2]),
            str(row[3]),
            str(row[4]),
            str(row[5]).upper(),
            str(row[6]).upper(),
        )
        for row in connection.execute(f"PRAGMA foreign_key_list({table})")
    }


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
    with closing(sqlite3.connect(":memory:")) as expected_connection, expected_connection:
        expected_connection.executescript(_SCHEMA)
        if _schema_objects(connection) != _schema_objects(expected_connection):
            raise ForgeJobStorageError("Unexpected Forge job database schema")
        for table, expected in _EXPECTED_COLUMNS.items():
            if _columns(connection, table) != expected or _column_shape(
                connection, table
            ) != _column_shape(expected_connection, table):
                raise ForgeJobStorageError("Incomplete Forge job database schema")
        for table in _OWNED_TABLES:
            if _index_shape(connection, table) != _index_shape(expected_connection, table):
                raise ForgeJobStorageError("Incomplete Forge job database indexes")
            if _foreign_key_shape(connection, table) != _foreign_key_shape(
                expected_connection, table
            ):
                raise ForgeJobStorageError("Incomplete Forge job database foreign keys")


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

# pyright: reportPrivateUsage=false
"""SQLite lifecycle, migration, event, and retention ownership."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from .contracts import JobState
from .errors import ForgeJobStorageError
from .repository_contract import (
    _OWNED_TABLES,
    _SCHEMA,
    _SCHEMA_VERSION,
    MAX_EVENTS,
    MAX_TERMINAL_JOBS,
    _columns,
    _validate_schema,
)


class RepositoryStorageMixin:
    def __init__(self, database: Path) -> None:
        self.database = database.parent.resolve() / database.name
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.database.parent.chmod(0o700)
        self._initialize()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        sidecars = (
            self.database,
            self.database.with_name(f"{self.database.name}-wal"),
            self.database.with_name(f"{self.database.name}-shm"),
        )
        for path in sidecars:
            if path.is_symlink():
                raise ForgeJobStorageError("Forge job storage must not use symlinks")
            if path.exists() and path.stat().st_uid != os.getuid():
                raise ForgeJobStorageError("Forge job storage has an unexpected owner")
        try:
            with self._connect() as connection:
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                tables = {
                    str(row[0])
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                    if row[0] != "sqlite_sequence"
                }
                if not tables:
                    if version != 0:
                        raise ForgeJobStorageError("Unsupported Forge job schema version")
                    connection.executescript(_SCHEMA)
                else:
                    if version not in {1, 2, 3, 4, _SCHEMA_VERSION}:
                        raise ForgeJobStorageError("Unsupported Forge job schema version")
                    if tables != _OWNED_TABLES:
                        raise ForgeJobStorageError("Unexpected Forge job database schema")
                    if version < _SCHEMA_VERSION:
                        self._migrate_to_v5(connection)
                if int(connection.execute("PRAGMA user_version").fetchone()[0]) != _SCHEMA_VERSION:
                    raise ForgeJobStorageError("Unsupported Forge job schema version")
                _validate_schema(connection)
                integrity = connection.execute("PRAGMA integrity_check(1)").fetchone()
                if integrity is None or str(integrity[0]).lower() != "ok":
                    raise ForgeJobStorageError("Forge job database integrity check failed")
        except sqlite3.DatabaseError as error:
            raise ForgeJobStorageError() from error
        for path in sidecars:
            if path.exists():
                path.chmod(0o600)

    @staticmethod
    def _migrate_to_v5(connection: sqlite3.Connection) -> None:
        """Atomically migrate a known v1-v4 repository to schema v5."""
        columns = _columns(connection, "forge_jobs")
        baseline = {
            "job_id",
            "workspace_id",
            "kind",
            "resource_key",
            "resource_key_hash",
            "revision",
            "sequence",
            "state",
            "payload_json",
            "attempt",
            "max_attempts",
            "lease_epoch",
            "lease_owner",
            "lease_expires_at",
            "result_code",
            "error_code",
            "created_at",
            "updated_at",
        }
        if not baseline.issubset(columns):
            raise ForgeJobStorageError("Incomplete Forge job database schema")
        connection.execute("BEGIN IMMEDIATE")
        progress_migrations = {
            "plan_digest": "ALTER TABLE forge_jobs ADD COLUMN plan_digest TEXT",
            "items_total": (
                "ALTER TABLE forge_jobs ADD COLUMN items_total INTEGER NOT NULL DEFAULT 0"
            ),
            "items_completed": (
                "ALTER TABLE forge_jobs ADD COLUMN items_completed INTEGER NOT NULL DEFAULT 0"
            ),
            "items_failed": (
                "ALTER TABLE forge_jobs ADD COLUMN items_failed INTEGER NOT NULL DEFAULT 0"
            ),
        }
        for column, statement in progress_migrations.items():
            if column not in columns:
                connection.execute(statement)
        if "admission_seq" not in columns:
            connection.execute(
                "ALTER TABLE forge_jobs ADD COLUMN admission_seq INTEGER NOT NULL DEFAULT 0"
            )
        rows = connection.execute(
            "SELECT job_id FROM forge_jobs ORDER BY created_at, rowid"
        ).fetchall()
        for admission_seq, row in enumerate(rows, 1):
            connection.execute(
                "UPDATE forge_jobs SET admission_seq=? WHERE job_id=?",
                (admission_seq, row["job_id"]),
            )
        connection.execute("DROP INDEX IF EXISTS forge_jobs_claim")
        connection.execute("DROP INDEX IF EXISTS forge_jobs_admission")
        connection.execute(
            "CREATE UNIQUE INDEX forge_jobs_admission ON forge_jobs(workspace_id, admission_seq)"
        )
        connection.execute(
            "CREATE INDEX forge_jobs_claim ON forge_jobs(workspace_id, state, admission_seq)"
        )
        connection.execute(
            """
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
                outcome TEXT NOT NULL CHECK(
                    outcome IN ('created','replaced','reactivated','deleted')
                ),
                state TEXT NOT NULL CHECK(state IN ('active','deleted')),
                receipt_sequence INTEGER NOT NULL,
                operation TEXT NOT NULL CHECK(
                    operation IN ('create','replace','reactivate','delete')
                ),
                accepted_at REAL NOT NULL,
                UNIQUE(workspace_id, operation_id),
                UNIQUE(workspace_id, document_key, revision_id),
                UNIQUE(workspace_id, receipt_sequence)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS forge_document_lifecycle_receipts_newest "
            "ON forge_document_lifecycle_receipts("
            "workspace_id, document_key, receipt_sequence DESC)"
        )
        connection.execute("PRAGMA user_version=5")

    @staticmethod
    def _next_admission_seq(connection: sqlite3.Connection, workspace_id: str) -> int:
        return int(
            connection.execute(
                "SELECT coalesce(max(admission_seq),0)+1 FROM forge_jobs WHERE workspace_id=?",
                (workspace_id,),
            ).fetchone()[0]
        )

    @staticmethod
    def _event(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        state: JobState,
        now: float,
        *,
        result_code: str | None = None,
        error_code: str | None = None,
    ) -> None:
        connection.execute(
            "INSERT INTO forge_job_events "
            "(job_id,workspace_id,kind,state,resource_key_hash,timestamp,result_code,error_code) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                row["job_id"],
                row["workspace_id"],
                row["kind"],
                state,
                row["resource_key_hash"],
                now,
                result_code,
                error_code,
            ),
        )

    def _prune(self, connection: sqlite3.Connection, now: float) -> None:
        connection.execute("DELETE FROM forge_job_subscriptions WHERE expires_at <= ?", (now,))
        cutoff = connection.execute(
            "SELECT event_seq FROM forge_job_events ORDER BY event_seq DESC LIMIT 1 OFFSET ?",
            (MAX_EVENTS - 1,),
        ).fetchone()
        if cutoff is not None:
            connection.execute(
                "DELETE FROM forge_job_subscriptions AS subscription "
                "WHERE subscription.expires_at>? AND EXISTS ("
                "SELECT 1 FROM forge_job_events AS event "
                "WHERE event.job_id=subscription.job_id "
                "AND event.event_seq>subscription.cursor AND event.event_seq<=?)",
                (now, int(cutoff["event_seq"])),
            )
        connection.execute(
            "DELETE FROM forge_jobs WHERE job_id IN ("
            "SELECT job_id FROM forge_jobs AS job WHERE state IN "
            "('succeeded','failed','superseded','canceled') "
            "AND NOT EXISTS (SELECT 1 FROM forge_job_subscriptions AS subscription "
            "WHERE subscription.job_id=job.job_id AND subscription.expires_at>?) "
            "ORDER BY updated_at DESC LIMIT -1 OFFSET ?)",
            (now, MAX_TERMINAL_JOBS),
        )
        connection.execute(
            "DELETE FROM forge_job_events AS event WHERE event.event_seq IN ("
            "SELECT event_seq FROM forge_job_events ORDER BY event_seq DESC LIMIT -1 OFFSET ?) "
            "AND NOT EXISTS (SELECT 1 FROM forge_job_subscriptions AS subscription "
            "WHERE subscription.job_id=event.job_id AND subscription.expires_at>? "
            "AND event.event_seq>subscription.cursor)",
            (MAX_EVENTS, now),
        )

# pyright: reportPrivateUsage=false
"""SQLite connection, event, and retention ownership."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from .contracts import JobState
from .repository_contract import (
    MAX_EVENTS,
    MAX_TERMINAL_JOBS,
)


class RepositoryStorageMixin:
    def __init__(self, database: Path) -> None:
        self.database = database.parent.resolve() / database.name
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.database.parent.chmod(0o700)
        initialize = getattr(self, "_initialize", None)
        if not callable(initialize):
            raise TypeError("Forge job repository requires canonical schema admission")
        initialize()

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

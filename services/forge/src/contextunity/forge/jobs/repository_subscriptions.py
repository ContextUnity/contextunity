# pyright: reportPrivateUsage=false
"""Bounded status, subscription, event, and cursor ownership."""

from __future__ import annotations

import hashlib
import time
import uuid

from .contracts import JobEvent, JobStatus, SubscriptionResult
from .errors import (
    ForgeJobCapacityError,
    ForgeJobConflictError,
    ForgeJobInvalidArgumentError,
    ForgeJobNotFoundError,
)
from .repository_contract import (
    MAX_CONSUMER_KEY_CHARS,
    MAX_EVENT_LIMIT,
    MAX_SUBSCRIPTION_SECONDS,
    MAX_SUBSCRIPTIONS,
    _job_state,
    _uuid,
    validate_text,
)
from .repository_storage import RepositoryStorageMixin


class RepositorySubscriptionsMixin(RepositoryStorageMixin):
    def status(self, *, workspace_id: str, job_id: str) -> JobStatus:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        job_id = _uuid(job_id, label="job ID")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT job.*,successor.state AS successor_state FROM forge_jobs AS job "
                "LEFT JOIN forge_jobs AS successor ON successor.job_id=job.successor_job_id "
                "WHERE job.workspace_id=? AND job.job_id=?",
                (workspace_id, job_id),
            ).fetchone()
        if row is None:
            raise ForgeJobNotFoundError()
        return {
            "job_id": str(row["job_id"]),
            "workspace_id": str(row["workspace_id"]),
            "kind": str(row["kind"]),
            "state": _job_state(row["state"]),
            "resource_key_hash": str(row["resource_key_hash"]),
            "revision": str(row["revision"]),
            "sequence": int(row["sequence"]),
            "attempt": int(row["attempt"]),
            "result_code": str(row["result_code"]) if row["result_code"] else None,
            "error_code": str(row["error_code"]) if row["error_code"] else None,
            "items_total": int(row["items_total"]),
            "items_completed": int(row["items_completed"]),
            "items_failed": int(row["items_failed"]),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
            "successor_job_id": (
                str(row["successor_job_id"]) if row["successor_job_id"] is not None else None
            ),
            "successor_state": _job_state(row["successor_state"])
            if row["successor_state"] is not None
            else None,
        }

    def subscribe(
        self,
        *,
        workspace_id: str,
        job_id: str,
        consumer_key: str,
        ttl_seconds: float = 300.0,
    ) -> SubscriptionResult:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        job_id = _uuid(job_id, label="job ID")
        consumer_key = validate_text(
            consumer_key,
            label="consumer key",
            maximum=MAX_CONSUMER_KEY_CHARS,
        )
        if ttl_seconds <= 0 or ttl_seconds > MAX_SUBSCRIPTION_SECONDS:
            raise ForgeJobInvalidArgumentError("Invalid subscription duration")
        consumer_hash = hashlib.sha256(consumer_key.encode()).hexdigest()
        now = time.time()
        expires_at = now + ttl_seconds
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if (
                connection.execute(
                    "SELECT 1 FROM forge_jobs WHERE workspace_id=? AND job_id=?",
                    (workspace_id, job_id),
                ).fetchone()
                is None
            ):
                raise ForgeJobNotFoundError()
            connection.execute("DELETE FROM forge_job_subscriptions WHERE expires_at <= ?", (now,))
            existing = connection.execute(
                "SELECT * FROM forge_job_subscriptions WHERE workspace_id=? "
                "AND consumer_key_hash=? AND job_id=?",
                (workspace_id, consumer_hash, job_id),
            ).fetchone()
            if existing is not None:
                connection.execute(
                    "UPDATE forge_job_subscriptions SET expires_at=?,updated_at=? "
                    "WHERE subscription_id=?",
                    (expires_at, now, existing["subscription_id"]),
                )
                return {
                    "subscription_id": str(existing["subscription_id"]),
                    "job_id": job_id,
                    "cursor": int(existing["cursor"]),
                    "expires_at": expires_at,
                }
            count = int(
                connection.execute("SELECT count(*) FROM forge_job_subscriptions").fetchone()[0]
            )
            if count >= MAX_SUBSCRIPTIONS:
                raise ForgeJobCapacityError("Forge job subscription capacity reached")
            subscription_id = str(uuid.uuid4())
            connection.execute(
                "INSERT INTO forge_job_subscriptions "
                "(subscription_id,workspace_id,consumer_key_hash,job_id,cursor,"
                "expires_at,created_at,updated_at) VALUES (?,?,?,?,0,?,?,?)",
                (subscription_id, workspace_id, consumer_hash, job_id, expires_at, now, now),
            )
            return {
                "subscription_id": subscription_id,
                "job_id": job_id,
                "cursor": 0,
                "expires_at": expires_at,
            }

    def read_events(
        self,
        *,
        workspace_id: str,
        subscription_id: str,
        limit: int = 20,
    ) -> list[JobEvent]:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        subscription_id = _uuid(subscription_id, label="subscription ID")
        if limit < 1 or limit > MAX_EVENT_LIMIT:
            raise ForgeJobInvalidArgumentError("Invalid event limit")
        now = time.time()
        with self._connect() as connection:
            subscription = connection.execute(
                "SELECT * FROM forge_job_subscriptions WHERE workspace_id=? AND subscription_id=?",
                (workspace_id, subscription_id),
            ).fetchone()
            if subscription is None or float(subscription["expires_at"]) <= now:
                raise ForgeJobNotFoundError("Forge job subscription was not found")
            rows = connection.execute(
                "SELECT event_seq,job_id,kind,state,resource_key_hash,timestamp,"
                "result_code,error_code FROM forge_job_events WHERE job_id=? AND event_seq>? "
                "ORDER BY event_seq LIMIT ?",
                (subscription["job_id"], subscription["cursor"], limit),
            ).fetchall()
        return [
            {
                "event_seq": int(row["event_seq"]),
                "job_id": str(row["job_id"]),
                "kind": str(row["kind"]),
                "state": _job_state(row["state"]),
                "resource_key_hash": str(row["resource_key_hash"]),
                "timestamp": float(row["timestamp"]),
                "result_code": str(row["result_code"]) if row["result_code"] else None,
                "error_code": str(row["error_code"]) if row["error_code"] else None,
            }
            for row in rows
        ]

    def subscription_cursor(
        self,
        *,
        workspace_id: str,
        subscription_id: str,
    ) -> int:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        subscription_id = _uuid(subscription_id, label="subscription ID")
        now = time.time()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT cursor,expires_at FROM forge_job_subscriptions "
                "WHERE workspace_id=? AND subscription_id=?",
                (workspace_id, subscription_id),
            ).fetchone()
        if row is None or float(row["expires_at"]) <= now:
            raise ForgeJobNotFoundError("Forge job subscription was not found")
        return int(row["cursor"])

    def acknowledge(
        self,
        *,
        workspace_id: str,
        subscription_id: str,
        cursor: int,
    ) -> None:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        subscription_id = _uuid(subscription_id, label="subscription ID")
        if cursor < 0:
            raise ForgeJobInvalidArgumentError("Invalid event cursor")
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            subscription = connection.execute(
                "SELECT * FROM forge_job_subscriptions WHERE workspace_id=? AND subscription_id=?",
                (workspace_id, subscription_id),
            ).fetchone()
            if subscription is None or float(subscription["expires_at"]) <= now:
                raise ForgeJobNotFoundError("Forge job subscription was not found")
            maximum = int(
                connection.execute(
                    "SELECT coalesce(max(event_seq),0) FROM forge_job_events WHERE job_id=?",
                    (subscription["job_id"],),
                ).fetchone()[0]
            )
            current = int(subscription["cursor"])
            if cursor < current or cursor > maximum:
                raise ForgeJobConflictError("Invalid Forge job event cursor transition")
            connection.execute(
                "UPDATE forge_job_subscriptions SET cursor=?,updated_at=? WHERE subscription_id=?",
                (cursor, now, subscription_id),
            )

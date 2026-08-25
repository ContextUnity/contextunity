# pyright: reportPrivateUsage=false
"""Claim, fencing, progress, and terminal transition ownership."""

from __future__ import annotations

import json
import math
import time

from contextunity.core.types import is_json_dict

from .contracts import (
    TERMINAL_JOB_STATES,
    WORKSPACE_PURGE_KIND,
    ClaimedJob,
    JobState,
)
from .errors import ForgeJobConflictError, ForgeJobInvalidArgumentError
from .repository_contract import MAX_LEASE_SECONDS, MAX_PROGRESS_ITEMS, validate_text
from .repository_fencing import RepositoryFencingMixin
from .repository_receipts import workspace_purge_fence


class RepositoryClaimsMixin(RepositoryFencingMixin):
    def claim(
        self,
        *,
        workspace_id: str,
        owner: str,
        lease_seconds: float = 60.0,
        job_id: str | None = None,
    ) -> ClaimedJob | None:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        owner = validate_text(owner, label="lease owner", maximum=128)
        if lease_seconds <= 0 or lease_seconds > MAX_LEASE_SECONDS:
            raise ForgeJobInvalidArgumentError("Invalid lease duration")
        if job_id is not None:
            job_id = validate_text(job_id, label="job ID", maximum=36)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            # The lease decision must use the instant exclusive admission succeeds,
            # not a timestamp taken while another SQLite writer holds the lock.
            now = time.time()
            expired = connection.execute(
                "SELECT * FROM forge_jobs WHERE workspace_id=? AND state='running' "
                "AND lease_expires_at <= ? ORDER BY admission_seq",
                (workspace_id, now),
            ).fetchall()
            for row in expired:
                if int(row["attempt"]) >= int(row["max_attempts"]):
                    connection.execute(
                        "UPDATE forge_jobs SET state='failed',lease_owner=NULL,"
                        "lease_expires_at=NULL,error_code='lease_expired',updated_at=? "
                        "WHERE job_id=?",
                        (now, row["job_id"]),
                    )
                    self._event(connection, row, "failed", now, error_code="lease_expired")
                else:
                    connection.execute(
                        "UPDATE forge_jobs SET state='queued',lease_owner=NULL,"
                        "lease_expires_at=NULL,error_code='lease_recovered',updated_at=? "
                        "WHERE job_id=?",
                        (now, row["job_id"]),
                    )
                    self._event(connection, row, "queued", now, error_code="lease_recovered")
            while True:
                if job_id is None:
                    row = connection.execute(
                        "SELECT * FROM forge_jobs WHERE workspace_id=? AND state='queued' "
                        "AND (ready_at<=? OR last_requested_at>?) "
                        "ORDER BY admission_seq LIMIT 1",
                        (workspace_id, now, now),
                    ).fetchone()
                else:
                    row = connection.execute(
                        "SELECT * FROM forge_jobs WHERE job_id=? AND workspace_id=? "
                        "AND state='queued' AND (ready_at<=? OR last_requested_at>?)",
                        (job_id, workspace_id, now, now),
                    ).fetchone()
                if row is None:
                    return None
                if row["kind"] != WORKSPACE_PURGE_KIND and workspace_purge_fence(
                    connection, workspace_id
                ):
                    return None
                try:
                    payload_raw: object = json.loads(str(row["payload_json"]))
                except (TypeError, json.JSONDecodeError):
                    payload_raw = None
                if is_json_dict(payload_raw):
                    break
                connection.execute(
                    "UPDATE forge_jobs SET state='failed',error_code='malformed_payload',"
                    "updated_at=? WHERE job_id=? AND state='queued'",
                    (now, row["job_id"]),
                )
                self._event(connection, row, "failed", now, error_code="malformed_payload")
            epoch = int(row["lease_epoch"]) + 1
            attempt = int(row["attempt"]) + 1
            connection.execute(
                "UPDATE forge_jobs SET state='running',attempt=?,lease_epoch=?,lease_owner=?,"
                "lease_expires_at=?,error_code=NULL,updated_at=? WHERE job_id=? AND state='queued'",
                (attempt, epoch, owner, now + lease_seconds, now, row["job_id"]),
            )
            claimed = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?",
                (row["job_id"],),
            ).fetchone()
            assert claimed is not None
            self._event(connection, claimed, "running", now)
            return {
                "job_id": str(claimed["job_id"]),
                "workspace_id": str(claimed["workspace_id"]),
                "kind": str(claimed["kind"]),
                "resource_key": str(claimed["resource_key"]),
                "revision": str(claimed["revision"]),
                "sequence": int(claimed["sequence"]),
                "payload": payload_raw,
                "attempt": attempt,
                "max_attempts": int(claimed["max_attempts"]),
                "plan_digest": (
                    str(claimed["plan_digest"]) if claimed["plan_digest"] is not None else None
                ),
                "items_total": int(claimed["items_total"]),
                "items_completed": int(claimed["items_completed"]),
                "items_failed": int(claimed["items_failed"]),
                "lease_epoch": epoch,
                "lease_owner": owner,
            }

    def claim_job(
        self,
        *,
        job_id: str,
        workspace_id: str,
        owner: str,
        lease_seconds: float = 60.0,
    ) -> ClaimedJob | None:
        """Claim only one admitted queued job without selecting another workspace job."""
        return self.claim(
            job_id=job_id,
            workspace_id=workspace_id,
            owner=owner,
            lease_seconds=lease_seconds,
        )

    def next_readiness_deadline(self, *, workspace_id: str) -> float | None:
        """Return the next durable deadline, clamped against the transaction clock."""
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        with self._connect() as connection:
            connection.execute("BEGIN")
            now = time.time()
            row = connection.execute(
                "SELECT ready_at,last_requested_at FROM forge_jobs "
                "WHERE workspace_id=? AND state='queued' ORDER BY ready_at,admission_seq LIMIT 1",
                (workspace_id,),
            ).fetchone()
        if row is None:
            return None
        ready_at = float(row["ready_at"])
        if not math.isfinite(ready_at) or float(row["last_requested_at"]) > now:
            return now
        return max(now, ready_at)

    def recover_interrupted(self, *, workspace_id: str) -> int:
        """Requeue work abandoned by a worker that released the exclusive lock."""
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            interrupted = connection.execute(
                "SELECT * FROM forge_jobs WHERE workspace_id=? AND state='running' "
                "ORDER BY admission_seq",
                (workspace_id,),
            ).fetchall()
            for row in interrupted:
                if int(row["attempt"]) >= int(row["max_attempts"]):
                    connection.execute(
                        "UPDATE forge_jobs SET state='failed',lease_owner=NULL,"
                        "lease_expires_at=NULL,error_code='worker_recovery_exhausted',updated_at=? "
                        "WHERE job_id=?",
                        (now, row["job_id"]),
                    )
                    self._event(
                        connection,
                        row,
                        "failed",
                        now,
                        error_code="worker_recovery_exhausted",
                    )
                else:
                    connection.execute(
                        "UPDATE forge_jobs SET state='queued',lease_owner=NULL,"
                        "lease_expires_at=NULL,error_code='worker_recovered',updated_at=? "
                        "WHERE job_id=?",
                        (now, row["job_id"]),
                    )
                    self._event(connection, row, "queued", now, error_code="worker_recovered")
            return len(interrupted)

    def _transition_claim(
        self,
        claim: ClaimedJob,
        *,
        state: JobState,
        result_code: str | None = None,
        error_code: str | None = None,
    ) -> None:
        if state not in TERMINAL_JOB_STATES and state != "queued":
            raise ForgeJobInvalidArgumentError("Invalid claimed job transition")
        if result_code is not None:
            result_code = validate_text(result_code, label="result code", maximum=128)
        if error_code is not None:
            error_code = validate_text(error_code, label="error code", maximum=128)
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?",
                (claim["job_id"],),
            ).fetchone()
            if (
                row is None
                or row["state"] != "running"
                or row["lease_owner"] != claim["lease_owner"]
                or int(row["lease_epoch"]) != claim["lease_epoch"]
                or float(row["lease_expires_at"] or 0) <= now
            ):
                raise ForgeJobConflictError()
            connection.execute(
                "UPDATE forge_jobs SET state=?,lease_owner=NULL,lease_expires_at=NULL,"
                "result_code=?,error_code=?,updated_at=? WHERE job_id=?",
                (state, result_code, error_code, now, claim["job_id"]),
            )
            self._event(
                connection,
                row,
                state,
                now,
                result_code=result_code,
                error_code=error_code,
            )
            self._prune(connection, now)

    def complete(self, claim: ClaimedJob, *, result_code: str) -> None:
        self._transition_claim(claim, state="succeeded", result_code=result_code)

    def supersede(self, claim: ClaimedJob, *, result_code: str = "newer_revision") -> None:
        self._transition_claim(claim, state="superseded", result_code=result_code)

    def renew(self, claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        """Extend one still-owned fenced lease without changing its epoch."""
        if lease_seconds <= 0 or lease_seconds > MAX_LEASE_SECONDS:
            raise ForgeJobInvalidArgumentError("Invalid lease duration")
        now = time.time()
        with self._connect() as connection:
            updated = connection.execute(
                "UPDATE forge_jobs SET lease_expires_at=?,updated_at=? WHERE job_id=? "
                "AND state='running' AND lease_owner=? AND lease_epoch=? "
                "AND lease_expires_at>?",
                (
                    now + lease_seconds,
                    now,
                    claim["job_id"],
                    claim["lease_owner"],
                    claim["lease_epoch"],
                    now,
                ),
            ).rowcount
        if updated != 1:
            raise ForgeJobConflictError()

    def assert_claim_active(self, claim: ClaimedJob) -> None:
        """Fail closed unless the claim still owns a live fenced lease."""
        now = time.time()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state,lease_owner,lease_epoch,lease_expires_at "
                "FROM forge_jobs WHERE job_id=?",
                (claim["job_id"],),
            ).fetchone()
        if (
            row is None
            or row["state"] != "running"
            or row["lease_owner"] != claim["lease_owner"]
            or int(row["lease_epoch"]) != claim["lease_epoch"]
            or float(row["lease_expires_at"] or 0) <= now
        ):
            raise ForgeJobConflictError()

    def bind_plan(
        self,
        claim: ClaimedJob,
        *,
        plan_digest: str,
        items_total: int,
    ) -> None:
        """Bind the first derived execution plan and reject retry-time drift."""
        plan_digest = validate_text(plan_digest, label="plan digest", maximum=128)
        if items_total < 0 or items_total > MAX_PROGRESS_ITEMS:
            raise ForgeJobInvalidArgumentError("Invalid Forge job plan size")
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?",
                (claim["job_id"],),
            ).fetchone()
            if (
                row is None
                or row["state"] != "running"
                or row["lease_owner"] != claim["lease_owner"]
                or int(row["lease_epoch"]) != claim["lease_epoch"]
                or float(row["lease_expires_at"] or 0) <= now
            ):
                raise ForgeJobConflictError()
            existing = row["plan_digest"]
            if existing is not None and (
                str(existing) != plan_digest or int(row["items_total"]) != items_total
            ):
                raise ForgeJobConflictError("Forge job execution plan changed")
            if existing is None:
                connection.execute(
                    "UPDATE forge_jobs SET plan_digest=?,items_total=?,updated_at=? WHERE job_id=?",
                    (plan_digest, items_total, now, claim["job_id"]),
                )

    def update_progress(
        self,
        claim: ClaimedJob,
        *,
        items_total: int,
        items_completed: int,
        items_failed: int,
    ) -> None:
        """Persist bounded monotonic progress under the active fenced lease."""
        if (
            items_total < 0
            or items_total > MAX_PROGRESS_ITEMS
            or items_completed < 0
            or items_failed < 0
            or items_completed + items_failed > items_total
        ):
            raise ForgeJobInvalidArgumentError("Invalid Forge job progress")
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?",
                (claim["job_id"],),
            ).fetchone()
            if (
                row is None
                or row["state"] != "running"
                or row["lease_owner"] != claim["lease_owner"]
                or int(row["lease_epoch"]) != claim["lease_epoch"]
                or float(row["lease_expires_at"] or 0) <= now
                or items_total < int(row["items_total"])
                or items_completed < int(row["items_completed"])
                or items_failed < int(row["items_failed"])
            ):
                raise ForgeJobConflictError("Invalid Forge job progress transition")
            updated = connection.execute(
                "UPDATE forge_jobs SET items_total=?,items_completed=?,items_failed=?,updated_at=? "
                "WHERE job_id=? AND state='running' AND lease_owner=? AND lease_epoch=? "
                "AND lease_expires_at>?",
                (
                    items_total,
                    items_completed,
                    items_failed,
                    now,
                    claim["job_id"],
                    claim["lease_owner"],
                    claim["lease_epoch"],
                    now,
                ),
            )
            if updated.rowcount != 1:
                raise ForgeJobConflictError("Invalid Forge job progress transition")

    def fail(self, claim: ClaimedJob, *, error_code: str, retryable: bool) -> None:
        if retryable and claim["attempt"] < claim["max_attempts"]:
            self._transition_claim(claim, state="queued", error_code=error_code)
        else:
            self._transition_claim(
                claim,
                state="failed",
                result_code="retry_exhausted" if retryable else None,
                error_code=error_code,
            )

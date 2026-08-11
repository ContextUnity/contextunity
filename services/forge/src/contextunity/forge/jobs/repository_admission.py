# pyright: reportPrivateUsage=false
"""Transactional admission and successor ownership for Forge jobs."""

from __future__ import annotations

import json
import time
import uuid

from contextunity.core.types import JsonDict

from .contracts import ALLOWED_JOB_KINDS, COALESCIBLE_JOB_KINDS, ClaimedJob, EnqueueResult
from .errors import ForgeJobCapacityError, ForgeJobConflictError, ForgeJobInvalidArgumentError
from .repository_contract import (
    MAX_ACTIVE_JOBS,
    MAX_PAYLOAD_BYTES,
    _job_state,
    _resource_hash,
    validate_text,
)
from .repository_storage import RepositoryStorageMixin


class RepositoryAdmissionMixin(RepositoryStorageMixin):
    def enqueue(
        self,
        *,
        workspace_id: str,
        kind: str,
        resource_key: str,
        revision: str,
        payload: JsonDict,
        max_attempts: int = 3,
    ) -> EnqueueResult:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        if kind not in ALLOWED_JOB_KINDS:
            raise ForgeJobInvalidArgumentError("Unregistered Forge job kind")
        resource_key = validate_text(resource_key, label="resource key")
        revision = validate_text(revision, label="revision", maximum=128)
        if max_attempts < 1 or max_attempts > 10:
            raise ForgeJobInvalidArgumentError("Invalid max attempts")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
            raise ForgeJobInvalidArgumentError("Forge job payload exceeds its byte bound")
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM forge_job_subscriptions WHERE expires_at <= ?",
                (now,),
            )
            active_count = int(
                connection.execute(
                    "SELECT count(*) FROM forge_jobs WHERE workspace_id=? "
                    "AND state IN ('queued','running')",
                    (workspace_id,),
                ).fetchone()[0]
            )
            existing = connection.execute(
                "SELECT * FROM forge_jobs WHERE workspace_id=? AND kind=? AND resource_key=? "
                "AND state IN ('queued','running') ORDER BY sequence DESC",
                (workspace_id, kind, resource_key),
            ).fetchall()
            for row in existing:
                if row["revision"] == revision:
                    return {
                        "job_id": str(row["job_id"]),
                        "state": _job_state(row["state"]),
                        "deduplicated": True,
                        "sequence": int(row["sequence"]),
                        "revision": revision,
                    }
            queued = (
                next((row for row in existing if row["state"] == "queued"), None)
                if kind in COALESCIBLE_JOB_KINDS
                else None
            )
            if queued is not None:
                connection.execute(
                    "UPDATE forge_jobs SET state='superseded',updated_at=?,"
                    "result_code='newer_revision' WHERE job_id=?",
                    (now, queued["job_id"]),
                )
                self._event(connection, queued, "superseded", now, result_code="newer_revision")
            elif active_count >= MAX_ACTIVE_JOBS:
                raise ForgeJobCapacityError()
            sequence = int(
                connection.execute(
                    "SELECT coalesce(max(sequence),0)+1 FROM forge_jobs "
                    "WHERE workspace_id=? AND kind=? AND resource_key=?",
                    (workspace_id, kind, resource_key),
                ).fetchone()[0]
            )
            admission_seq = self._next_admission_seq(connection, workspace_id)
            job_id = str(uuid.uuid4())
            resource_key_hash = _resource_hash(resource_key)
            connection.execute(
                "INSERT INTO forge_jobs "
                "(job_id,workspace_id,kind,resource_key,resource_key_hash,revision,sequence,"
                "admission_seq,state,payload_json,max_attempts,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,'queued',?,?,?,?)",
                (
                    job_id,
                    workspace_id,
                    kind,
                    resource_key,
                    resource_key_hash,
                    revision,
                    sequence,
                    admission_seq,
                    encoded,
                    max_attempts,
                    now,
                    now,
                ),
            )
            row = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            assert row is not None
            self._event(connection, row, "queued", now)
            self._prune(connection, now)
            return {
                "job_id": job_id,
                "state": "queued",
                "deduplicated": False,
                "sequence": sequence,
                "revision": revision,
            }

    def replace_with_successor(
        self,
        claim: ClaimedJob,
        *,
        revision: str,
        payload: JsonDict,
    ) -> EnqueueResult:
        """Atomically supersede one fenced claim and admit its latest revision."""
        revision = validate_text(revision, label="revision", maximum=128)
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
            raise ForgeJobInvalidArgumentError("Forge job payload exceeds its byte bound")
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?",
                (claim["job_id"],),
            ).fetchone()
            if (
                current is None
                or current["state"] != "running"
                or current["lease_owner"] != claim["lease_owner"]
                or int(current["lease_epoch"]) != claim["lease_epoch"]
                or float(current["lease_expires_at"] or 0) <= now
            ):
                raise ForgeJobConflictError()
            existing = connection.execute(
                "SELECT * FROM forge_jobs WHERE workspace_id=? AND kind=? AND resource_key=? "
                "AND revision=? AND state IN ('queued','running') AND job_id<>? "
                "ORDER BY sequence DESC LIMIT 1",
                (
                    claim["workspace_id"],
                    claim["kind"],
                    claim["resource_key"],
                    revision,
                    claim["job_id"],
                ),
            ).fetchone()
            connection.execute(
                "UPDATE forge_jobs SET state='superseded',lease_owner=NULL,lease_expires_at=NULL,"
                "result_code='newer_revision',updated_at=? WHERE job_id=?",
                (now, claim["job_id"]),
            )
            self._event(connection, current, "superseded", now, result_code="newer_revision")
            if existing is not None:
                result: EnqueueResult = {
                    "job_id": str(existing["job_id"]),
                    "state": _job_state(existing["state"]),
                    "deduplicated": True,
                    "sequence": int(existing["sequence"]),
                    "revision": revision,
                }
                self._prune(connection, now)
                return result
            queued = connection.execute(
                "SELECT * FROM forge_jobs WHERE workspace_id=? AND kind=? AND resource_key=? "
                "AND state='queued'",
                (claim["workspace_id"], claim["kind"], claim["resource_key"]),
            ).fetchall()
            for row in queued:
                connection.execute(
                    "UPDATE forge_jobs SET state='superseded',result_code='newer_revision',"
                    "updated_at=? WHERE job_id=?",
                    (now, row["job_id"]),
                )
                self._event(connection, row, "superseded", now, result_code="newer_revision")
            sequence = int(
                connection.execute(
                    "SELECT coalesce(max(sequence),0)+1 FROM forge_jobs "
                    "WHERE workspace_id=? AND kind=? AND resource_key=?",
                    (claim["workspace_id"], claim["kind"], claim["resource_key"]),
                ).fetchone()[0]
            )
            admission_seq = self._next_admission_seq(connection, claim["workspace_id"])
            job_id = str(uuid.uuid4())
            connection.execute(
                "INSERT INTO forge_jobs "
                "(job_id,workspace_id,kind,resource_key,resource_key_hash,revision,sequence,"
                "admission_seq,state,payload_json,max_attempts,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?, 'queued',?,?,?,?)",
                (
                    job_id,
                    claim["workspace_id"],
                    claim["kind"],
                    claim["resource_key"],
                    _resource_hash(claim["resource_key"]),
                    revision,
                    sequence,
                    admission_seq,
                    encoded,
                    claim["max_attempts"],
                    now,
                    now,
                ),
            )
            successor = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            assert successor is not None
            self._event(connection, successor, "queued", now)
            result = {
                "job_id": job_id,
                "state": "queued",
                "deduplicated": False,
                "sequence": sequence,
                "revision": revision,
            }
            self._prune(connection, now)
            return result

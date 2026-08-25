# pyright: reportPrivateUsage=false
"""Transactional admission and successor ownership for Forge jobs."""

from __future__ import annotations

import json
import time
import uuid

from contextunity.core.types import JsonDict

from .contracts import (
    ALLOWED_JOB_KINDS,
    COALESCIBLE_JOB_KINDS,
    WORKSPACE_PURGE_KIND,
    ClaimedJob,
    EnqueueResult,
    SuccessorReplacementResult,
)
from .errors import (
    ForgeJobCapacityError,
    ForgeJobConflictError,
    ForgeJobHandlerError,
    ForgeJobInvalidArgumentError,
)
from .repository_contract import (
    MAX_ACTIVE_JOBS,
    MAX_PAYLOAD_BYTES,
    EnqueuePolicy,
    _job_state,
    _resource_hash,
    validate_text,
)
from .repository_purge_inventory import (
    build_workspace_purge_payload_from_latest_active_receipts,
    validate_workspace_purge_instance_token,
)
from .repository_receipts import _receipt_from_row, workspace_purge_fence
from .repository_storage import RepositoryStorageMixin


def _ready_at(now: float, first_requested_at: float, policy: EnqueuePolicy) -> float:
    return (
        now
        if policy.immediately_eligible
        else min(first_requested_at + policy.max_delay_seconds, now + policy.quiet_delay_seconds)
    )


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
        policy: EnqueuePolicy | None = None,
        exclusive_workspace: bool = False,
    ) -> EnqueueResult:
        """Admit one ordinary Forge job; purge authority has a dedicated entry point."""
        if kind == WORKSPACE_PURGE_KIND or exclusive_workspace:
            raise ForgeJobInvalidArgumentError("Workspace purge requires dedicated admission")
        return self._enqueue(
            workspace_id=workspace_id,
            kind=kind,
            resource_key=resource_key,
            revision=revision,
            payload=payload,
            max_attempts=max_attempts,
            policy=policy,
        )

    def _enqueue(
        self,
        *,
        workspace_id: str,
        kind: str,
        resource_key: str,
        revision: str,
        payload: JsonDict,
        max_attempts: int = 3,
        policy: EnqueuePolicy | None = None,
        exclusive_workspace: bool = False,
        workspace_purge_instance_token: str | None = None,
    ) -> EnqueueResult:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        if kind not in ALLOWED_JOB_KINDS:
            raise ForgeJobInvalidArgumentError("Unregistered Forge job kind")
        resource_key = validate_text(resource_key, label="resource key")
        revision = validate_text(revision, label="revision", maximum=128)
        if max_attempts < 1 or max_attempts > 10:
            raise ForgeJobInvalidArgumentError("Invalid max attempts")
        enqueue_policy = policy or EnqueuePolicy()
        enqueue_policy.validate()
        if kind == WORKSPACE_PURGE_KIND:
            if workspace_purge_instance_token is None or not exclusive_workspace:
                raise ForgeJobInvalidArgumentError("Invalid workspace purge admission")
            try:
                workspace_purge_instance_token = validate_workspace_purge_instance_token(
                    workspace_purge_instance_token
                )
            except ForgeJobHandlerError:
                raise ForgeJobInvalidArgumentError("Invalid workspace purge instance token")
        elif workspace_purge_instance_token is not None or exclusive_workspace:
            raise ForgeJobInvalidArgumentError("Invalid workspace purge admission")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if kind != WORKSPACE_PURGE_KIND and workspace_purge_fence(connection, workspace_id):
                raise ForgeJobCapacityError()
            if workspace_purge_instance_token is not None:
                payload = build_workspace_purge_payload_from_latest_active_receipts(
                    connection,
                    workspace=workspace_id,
                    instance_token=workspace_purge_instance_token,
                    receipt_from_row=_receipt_from_row,
                )
            encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
            if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
                raise ForgeJobInvalidArgumentError("Forge job payload exceeds its byte bound")
            now = time.time()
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
            if exclusive_workspace and active_count:
                exact = connection.execute(
                    "SELECT 1 FROM forge_jobs WHERE workspace_id=? AND kind=? AND resource_key=? "
                    "AND revision=? AND state IN ('queued','running')",
                    (workspace_id, kind, resource_key, revision),
                ).fetchone()
                if exact is None:
                    raise ForgeJobCapacityError()
            existing = connection.execute(
                "SELECT * FROM forge_jobs WHERE workspace_id=? AND kind=? AND resource_key=? "
                "AND state IN ('queued','running') ORDER BY sequence DESC",
                (workspace_id, kind, resource_key),
            ).fetchall()
            for row in existing:
                if row["revision"] == revision:
                    if row["state"] == "queued":
                        first_requested_at = float(row["first_requested_at"])
                        ready_at = _ready_at(now, first_requested_at, enqueue_policy)
                        connection.execute(
                            "UPDATE forge_jobs SET ready_at=?,last_requested_at=?,updated_at=? "
                            "WHERE job_id=? AND state='queued'",
                            (ready_at, now, now, row["job_id"]),
                        )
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
            first_requested_at = float(existing[0]["first_requested_at"]) if existing else now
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
            ready_at = _ready_at(now, first_requested_at, enqueue_policy)
            job_id = str(uuid.uuid4())
            resource_key_hash = _resource_hash(resource_key)
            connection.execute(
                "INSERT INTO forge_jobs "
                "(job_id,workspace_id,kind,resource_key,resource_key_hash,revision,sequence,"
                "admission_seq,state,payload_json,max_attempts,ready_at,first_requested_at,"
                "last_requested_at,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,'queued',?,?,?,?,?,?,?)",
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
                    ready_at,
                    first_requested_at,
                    now,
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

    def admit_workspace_purge(
        self,
        *,
        workspace_id: str,
        instance_token: str,
        revision: str,
    ) -> EnqueueResult:
        """Atomically snapshot one orphan's receipt inventory and admit its exact purge job."""
        return self._enqueue(
            workspace_id=workspace_id,
            kind=WORKSPACE_PURGE_KIND,
            resource_key="workspace-purge",
            revision=revision,
            payload={},
            exclusive_workspace=True,
            workspace_purge_instance_token=instance_token,
        )

    def replace_with_successor(
        self,
        claim: ClaimedJob,
        *,
        revision: str,
        payload: JsonDict,
        policy: EnqueuePolicy | None = None,
        candidate_plan_digest: str | None = None,
    ) -> SuccessorReplacementResult:
        """Atomically supersede one fenced claim and admit its latest revision."""
        revision = validate_text(revision, label="revision", maximum=128)
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
            raise ForgeJobInvalidArgumentError("Forge job payload exceeds its byte bound")
        enqueue_policy = policy or EnqueuePolicy()
        enqueue_policy.validate()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = time.time()
            current = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?", (claim["job_id"],)
            ).fetchone()
            if current is not None and current["state"] == "superseded":
                successor_id = current["successor_job_id"]
                if successor_id is not None:
                    successor = connection.execute(
                        "SELECT * FROM forge_jobs WHERE job_id=? AND revision=?",
                        (successor_id, revision),
                    ).fetchone()
                    if successor is not None:
                        return {
                            "job_id": str(successor["job_id"]),
                            "state": _job_state(successor["state"]),
                            "deduplicated": True,
                            "sequence": int(successor["sequence"]),
                            "revision": revision,
                            "outcome": "admitted",
                        }
            if (
                current is None
                or current["state"] != "running"
                or current["lease_owner"] != claim["lease_owner"]
                or int(current["lease_epoch"]) != claim["lease_epoch"]
                or float(current["lease_expires_at"] or 0) <= now
            ):
                raise ForgeJobConflictError()
            if candidate_plan_digest is not None:
                candidate_plan_digest = validate_text(
                    candidate_plan_digest, label="candidate plan digest", maximum=128
                )
                if current["plan_digest"] in {None, candidate_plan_digest}:
                    return {
                        "job_id": str(current["job_id"]),
                        "state": _job_state(current["state"]),
                        "deduplicated": True,
                        "sequence": int(current["sequence"]),
                        "revision": str(current["revision"]),
                        "outcome": "same_plan",
                    }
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
            if existing is not None:
                connection.execute(
                    "UPDATE forge_jobs SET state='superseded',lease_owner=NULL,"
                    "lease_expires_at=NULL,"
                    "result_code='newer_revision',successor_job_id=?,updated_at=? WHERE job_id=?",
                    (existing["job_id"], now, claim["job_id"]),
                )
                self._event(connection, current, "superseded", now, result_code="newer_revision")
                if existing["state"] == "queued" and enqueue_policy.recovery_continuation:
                    connection.execute(
                        "UPDATE forge_jobs SET ready_at=?,updated_at=? "
                        "WHERE job_id=? AND state='queued'",
                        (now, now, existing["job_id"]),
                    )
                result: EnqueueResult = {
                    "job_id": str(existing["job_id"]),
                    "state": _job_state(existing["state"]),
                    "deduplicated": True,
                    "sequence": int(existing["sequence"]),
                    "revision": revision,
                }
                self._prune(connection, now)
                return {**result, "outcome": "admitted"}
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
            first_requested_at = float(current["first_requested_at"])
            ready_at = _ready_at(now, first_requested_at, enqueue_policy)
            job_id = str(uuid.uuid4())
            connection.execute(
                "INSERT INTO forge_jobs "
                "(job_id,workspace_id,kind,resource_key,resource_key_hash,revision,sequence,"
                "admission_seq,state,payload_json,max_attempts,ready_at,first_requested_at,"
                "last_requested_at,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?, 'queued',?,?,?,?,?,?,?)",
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
                    ready_at,
                    first_requested_at,
                    now,
                    now,
                    now,
                ),
            )
            successor = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            assert successor is not None
            connection.execute(
                "UPDATE forge_jobs SET state='superseded',lease_owner=NULL,lease_expires_at=NULL,"
                "result_code='newer_revision',successor_job_id=?,updated_at=? WHERE job_id=?",
                (job_id, now, claim["job_id"]),
            )
            self._event(connection, current, "superseded", now, result_code="newer_revision")
            self._event(connection, successor, "queued", now)
            result = {
                "job_id": job_id,
                "state": "queued",
                "deduplicated": False,
                "sequence": sequence,
                "revision": revision,
            }
            self._prune(connection, now)
            return {**result, "outcome": "admitted"}

"""SQLite hot reservation, finalize, and user-bound artifact reads."""

from __future__ import annotations

from contextunity.core.sdk.execution_trace_artifacts import ProtectedExecutionTraceArtifactEnvelope
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.trace_artifact_user_binding import require_row_artifact_user

from .codecs import json_dumps, json_loads
from .connection import SqliteConnectionMixin


def _optional_json(value: object) -> object:
    return json_loads(str(value)) if value is not None else None


class TraceArtifactHotMixin(SqliteConnectionMixin):
    """Create, CAS-finalize, and read one user-bound hot artifact."""

    async def reserve_execution_trace_artifact(
        self,
        *,
        envelope: ProtectedExecutionTraceArtifactEnvelope,
        lifecycle_profile_id: str,
        request_bytes: int,
    ) -> JsonDict:
        """Create or idempotently replay one protected request reservation."""
        identity = envelope.identity
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """SELECT artifact_id, reservation_digest, revision, protected_envelope,
                          archive_receipt
                   FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND graph_run_id = ?
                     AND provider_attempt_id = ? AND artifact_kind = ?""",
                (
                    identity.tenant_id,
                    identity.project_id,
                    str(identity.graph_run_id),
                    str(identity.provider_attempt_id),
                    identity.artifact_kind,
                ),
            ).fetchone()
            if existing is not None:
                require_row_artifact_user(
                    _optional_json(existing[3]),
                    _optional_json(existing[4]),
                    identity.user_id,
                )
                if str(existing[1]) != envelope.content_digest:
                    raise BrainValidationError("conflicting trace artifact reservation")
                db.commit()
                return {
                    "artifact_id": str(existing[0]),
                    "content_digest": str(existing[1]),
                    "revision": int(existing[2]),
                    "outcome": "duplicate",
                }
            _ = db.execute(
                """INSERT INTO execution_trace_artifacts (
                       artifact_id, tenant_id, project_id, trace_id, graph_run_id,
                       invocation_id, provider_attempt_id, artifact_kind, content_schema,
                       capture_state, storage_state, lifecycle_profile_id, content_digest,
                       reservation_digest, protected_envelope, request_bytes, response_bytes,
                       revision
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'captured', 'hot', ?, ?, ?, ?, ?, 0, 1)""",
                (
                    str(envelope.artifact_id),
                    identity.tenant_id,
                    identity.project_id,
                    str(identity.trace_id),
                    str(identity.graph_run_id),
                    str(identity.invocation_id),
                    str(identity.provider_attempt_id),
                    identity.artifact_kind,
                    "contextunity.model-io-content/v1",
                    lifecycle_profile_id,
                    envelope.content_digest,
                    envelope.content_digest,
                    json_dumps(envelope.model_dump(mode="json")),
                    request_bytes,
                ),
            )
            db.commit()
        return {
            "artifact_id": str(envelope.artifact_id),
            "content_digest": envelope.content_digest,
            "revision": 1,
            "outcome": "created",
        }

    async def finalize_execution_trace_artifact(
        self,
        *,
        envelope: ProtectedExecutionTraceArtifactEnvelope,
        expected_revision: int,
        request_bytes: int,
        response_bytes: int,
    ) -> JsonDict:
        """Replace the request reservation with one protected terminal snapshot."""
        identity = envelope.identity
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """SELECT content_digest, revision, storage_state, protected_envelope,
                          archive_receipt
                   FROM execution_trace_artifacts
                   WHERE artifact_id = ? AND tenant_id = ? AND project_id = ?
                     AND graph_run_id = ? AND provider_attempt_id = ?""",
                (
                    str(envelope.artifact_id),
                    identity.tenant_id,
                    identity.project_id,
                    str(identity.graph_run_id),
                    str(identity.provider_attempt_id),
                ),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact reservation is missing")
            require_row_artifact_user(
                _optional_json(existing[3]),
                _optional_json(existing[4]),
                identity.user_id,
            )
            stored_digest = str(existing[0])
            revision = int(existing[1])
            if stored_digest == envelope.content_digest and revision > expected_revision:
                if revision != 2 or expected_revision != 1 or str(existing[2]) != "hot":
                    raise BrainValidationError("trace artifact finalize lifecycle conflict")
                db.commit()
                return {
                    "artifact_id": str(envelope.artifact_id),
                    "content_digest": stored_digest,
                    "storage_state": "hot",
                    "revision": revision,
                    "outcome": "duplicate",
                }
            if expected_revision != 1 or revision != expected_revision or str(existing[2]) != "hot":
                raise BrainValidationError("trace artifact finalize CAS conflict")
            _ = db.execute(
                """UPDATE execution_trace_artifacts
                   SET content_digest = ?, protected_envelope = ?, request_bytes = ?,
                       response_bytes = ?, revision = revision + 1,
                       updated_at = datetime('now')
                   WHERE artifact_id = ? AND revision = ?""",
                (
                    envelope.content_digest,
                    json_dumps(envelope.model_dump(mode="json")),
                    request_bytes,
                    response_bytes,
                    str(envelope.artifact_id),
                    expected_revision,
                ),
            )
            db.commit()
        return {
            "artifact_id": str(envelope.artifact_id),
            "content_digest": envelope.content_digest,
            "storage_state": "hot",
            "revision": expected_revision + 1,
            "outcome": "finalized",
        }

    async def get_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
    ) -> JsonDict | None:
        """Read one protected envelope only for the authenticated bound user."""
        with self._get_connection() as db:
            row = db.execute(
                """SELECT artifact_id, tenant_id, project_id, trace_id, graph_run_id,
                          invocation_id, provider_attempt_id, artifact_kind, content_schema,
                          capture_state, storage_state, lifecycle_profile_id, content_digest,
                          reservation_digest, protected_envelope, archive_receipt,
                          request_bytes, response_bytes, revision, created_at, updated_at,
                          purged_at
                   FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?""",
                (tenant_id, project_id, artifact_id),
            ).fetchone()
        if row is None:
            return None
        envelope = json_loads(str(row[14])) if row[14] is not None else None
        archive_receipt = json_loads(str(row[15])) if row[15] is not None else None
        require_row_artifact_user(envelope, archive_receipt, user_id)
        return {
            "artifact_id": str(row[0]),
            "tenant_id": str(row[1]),
            "project_id": str(row[2]),
            "trace_id": str(row[3]),
            "graph_run_id": str(row[4]),
            "invocation_id": str(row[5]),
            "provider_attempt_id": str(row[6]),
            "artifact_kind": str(row[7]),
            "content_schema": str(row[8]),
            "capture_state": str(row[9]),
            "storage_state": str(row[10]),
            "lifecycle_profile_id": str(row[11]),
            "content_digest": str(row[12]),
            "reservation_digest": str(row[13]),
            "protected_envelope": envelope,
            "archive_receipt": archive_receipt,
            "request_bytes": int(row[16]),
            "response_bytes": int(row[17]),
            "revision": int(row[18]),
            "created_at": str(row[19]),
            "updated_at": str(row[20]),
            "purged_at": None if row[21] is None else str(row[21]),
        }


__all__ = ["TraceArtifactHotMixin"]

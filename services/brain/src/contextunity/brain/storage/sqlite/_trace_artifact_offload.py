"""SQLite archive and restore CAS for user-bound execution-trace artifacts."""

from __future__ import annotations

from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.trace_artifact_user_binding import require_row_artifact_user

from .codecs import json_dumps, json_loads
from .connection import SqliteConnectionMixin


def _optional_json(value: object) -> object:
    return json_loads(str(value)) if value is not None else None


class TraceArtifactOffloadMixin(SqliteConnectionMixin):
    """Claim, cold-offload, and restore one user-bound artifact by CAS."""

    async def begin_archive_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
        expected_revision: int,
    ) -> JsonDict:
        """Claim one finalized hot artifact for cold offload by CAS."""
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'hot'""",
                (tenant_id, project_id, artifact_id, expected_revision),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact archive CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'archiving', revision = revision + 1
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'hot'""",
                (tenant_id, project_id, artifact_id, expected_revision),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact archive CAS conflict")
            db.commit()
        return {
            "artifact_id": artifact_id,
            "storage_state": "archiving",
            "revision": expected_revision + 1,
        }

    async def rollback_archive_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
        expected_revision: int,
    ) -> JsonDict:
        """Restore hot authority at the pre-claim revision without a cold receipt."""
        claim_revision = expected_revision + 1
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'archiving'
                     AND protected_envelope IS NOT NULL AND archive_receipt IS NULL""",
                (tenant_id, project_id, artifact_id, claim_revision),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact archive rollback CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'hot', revision = ?
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'archiving'
                     AND protected_envelope IS NOT NULL AND archive_receipt IS NULL""",
                (
                    expected_revision,
                    tenant_id,
                    project_id,
                    artifact_id,
                    claim_revision,
                ),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact archive rollback CAS conflict")
            db.commit()
        return {
            "artifact_id": artifact_id,
            "storage_state": "hot",
            "revision": expected_revision,
        }

    async def archive_execution_trace_artifact(
        self,
        *,
        receipt: ExecutionTraceArtifactArchiveReceipt,
        expected_revision: int,
    ) -> JsonDict:
        """Move one exact hot envelope to a URI-free cold receipt by CAS."""
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND content_digest = ? AND revision = ? AND storage_state = 'archiving'""",
                (
                    receipt.identity.tenant_id,
                    receipt.identity.project_id,
                    str(receipt.artifact_id),
                    receipt.content_digest,
                    expected_revision,
                ),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact archive CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                receipt.identity.user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET protected_envelope = NULL, archive_receipt = ?,
                       storage_state = 'cold', revision = revision + 1,
                       updated_at = datetime('now')
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND content_digest = ? AND revision = ? AND storage_state = 'archiving'""",
                (
                    json_dumps(receipt.model_dump(mode="json")),
                    receipt.identity.tenant_id,
                    receipt.identity.project_id,
                    str(receipt.artifact_id),
                    receipt.content_digest,
                    expected_revision,
                ),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact archive CAS conflict")
            db.commit()
        return {
            "artifact_id": str(receipt.artifact_id),
            "storage_state": "cold",
            "revision": expected_revision + 1,
        }

    async def begin_restore_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
        expected_revision: int,
    ) -> JsonDict:
        """Claim one cold artifact for restore by CAS."""
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'cold'""",
                (tenant_id, project_id, artifact_id, expected_revision),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact restore CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'restoring', revision = revision + 1,
                       updated_at = datetime('now')
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'cold'""",
                (tenant_id, project_id, artifact_id, expected_revision),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact restore CAS conflict")
            db.commit()
        return {
            "artifact_id": artifact_id,
            "storage_state": "restoring",
            "revision": expected_revision + 1,
        }

    async def stage_restore_execution_trace_artifact(
        self,
        *,
        envelope: ProtectedExecutionTraceArtifactEnvelope,
        expected_revision: int,
    ) -> JsonDict:
        """Persist identity-verified ciphertext while retaining the restore claim."""
        identity = envelope.identity
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND graph_run_id = ? AND provider_attempt_id = ?
                     AND content_digest = ? AND revision = ?
                     AND storage_state = 'restoring' AND protected_envelope IS NULL""",
                (
                    identity.tenant_id,
                    identity.project_id,
                    str(envelope.artifact_id),
                    str(identity.graph_run_id),
                    str(identity.provider_attempt_id),
                    envelope.content_digest,
                    expected_revision,
                ),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact restore staging CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                identity.user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET protected_envelope = ?, revision = revision + 1,
                       updated_at = datetime('now')
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND graph_run_id = ? AND provider_attempt_id = ?
                     AND content_digest = ? AND revision = ?
                     AND storage_state = 'restoring' AND protected_envelope IS NULL""",
                (
                    json_dumps(envelope.model_dump(mode="json")),
                    identity.tenant_id,
                    identity.project_id,
                    str(envelope.artifact_id),
                    str(identity.graph_run_id),
                    str(identity.provider_attempt_id),
                    envelope.content_digest,
                    expected_revision,
                ),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact restore staging CAS conflict")
            db.commit()
        return {
            "artifact_id": str(envelope.artifact_id),
            "storage_state": "restoring",
            "revision": expected_revision + 1,
        }

    async def complete_restore_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
        expected_revision: int,
    ) -> JsonDict:
        """Commit hot authority and clear the cold receipt by CAS."""
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'restoring'
                     AND protected_envelope IS NOT NULL""",
                (tenant_id, project_id, artifact_id, expected_revision),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact restore completion CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET archive_receipt = NULL, storage_state = 'hot',
                       revision = revision + 1, updated_at = datetime('now')
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'restoring'
                     AND protected_envelope IS NOT NULL""",
                (tenant_id, project_id, artifact_id, expected_revision),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact restore completion CAS conflict")
            db.commit()
        return {
            "artifact_id": artifact_id,
            "storage_state": "hot",
            "revision": expected_revision + 1,
        }


__all__ = ["TraceArtifactOffloadMixin"]

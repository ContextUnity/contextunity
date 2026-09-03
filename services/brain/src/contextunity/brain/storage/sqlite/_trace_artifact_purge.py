"""SQLite purge CAS for user-bound execution-trace artifacts."""

from __future__ import annotations

from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.trace_artifact_user_binding import (
    identity_tombstone,
    require_row_artifact_user,
)

from .codecs import json_dumps, json_loads
from .connection import SqliteConnectionMixin


def _optional_json(value: object) -> object:
    return json_loads(str(value)) if value is not None else None


class TraceArtifactPurgeMixin(SqliteConnectionMixin):
    """Claim and tombstone one user-bound artifact by CAS."""

    async def begin_purge_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
        expected_revision: int,
        legal_hold: bool,
    ) -> JsonDict:
        """Claim one stable hot or cold artifact for resumable purge."""
        if legal_hold:
            raise BrainValidationError("trace artifact is under legal hold")
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state IN ('hot', 'cold')""",
                (tenant_id, project_id, artifact_id, expected_revision),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact purge CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                user_id,
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'purging', revision = revision + 1,
                       updated_at = datetime('now')
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state IN ('hot', 'cold')""",
                (tenant_id, project_id, artifact_id, expected_revision),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact purge CAS conflict")
            db.commit()
        return {
            "artifact_id": artifact_id,
            "storage_state": "purging",
            "revision": expected_revision + 1,
        }

    async def purge_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
        expected_revision: int,
        legal_hold: bool,
    ) -> JsonDict:
        """Remove ciphertext while preserving a minimal trace-bound tombstone."""
        if legal_hold:
            raise BrainValidationError("trace artifact is under legal hold")
        with self._get_connection() as db:
            existing = db.execute(
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'purging'""",
                (tenant_id, project_id, artifact_id, expected_revision),
            ).fetchone()
            if existing is None:
                raise BrainValidationError("trace artifact purge CAS conflict")
            require_row_artifact_user(
                _optional_json(existing[0]),
                _optional_json(existing[1]),
                user_id,
            )
            tombstone = json_dumps(
                identity_tombstone(
                    _optional_json(existing[0]),
                    _optional_json(existing[1]),
                )
            )
            cursor = db.execute(
                """UPDATE execution_trace_artifacts
                   SET protected_envelope = NULL, archive_receipt = ?,
                       storage_state = 'purged',
                       revision = revision + 1, purged_at = datetime('now'),
                       updated_at = datetime('now')
                   WHERE tenant_id = ? AND project_id = ? AND artifact_id = ?
                     AND revision = ? AND storage_state = 'purging'""",
                (tombstone, tenant_id, project_id, artifact_id, expected_revision),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("trace artifact purge CAS conflict")
            db.commit()
        return {
            "artifact_id": artifact_id,
            "storage_state": "purged",
            "revision": expected_revision + 1,
        }


__all__ = ["TraceArtifactPurgeMixin"]

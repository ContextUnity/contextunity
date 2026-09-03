"""PostgreSQL purge CAS for user-bound execution-trace artifacts."""

from __future__ import annotations

from abc import ABC

from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.trace_artifact_user_binding import (
    identity_tombstone,
    require_row_artifact_user,
)

from ._trace_artifact_rows import row_blobs
from .base import PostgresStoreBase
from .helpers import Json, fetch_all


class TraceArtifactPurgeMixin(PostgresStoreBase, ABC):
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
        if legal_hold:
            raise BrainValidationError("trace artifact is under legal hold")
        async with await self.tenant_connection(tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s
                     AND storage_state IN ('hot', 'cold')
                   FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact purge CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'purging', revision = revision + 1,
                       updated_at = now()
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s
                     AND storage_state IN ('hot', 'cold')
                   RETURNING revision""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact purge CAS conflict")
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
        if legal_hold:
            raise BrainValidationError("trace artifact is under legal hold")
        async with await self.tenant_connection(tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s AND storage_state = 'purging'
                   FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact purge CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, user_id)
            tombstone = identity_tombstone(envelope_blob, receipt_blob)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET protected_envelope = NULL, archive_receipt = %(archive_receipt)s,
                       storage_state = 'purged',
                       revision = revision + 1, purged_at = now(), updated_at = now()
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s AND storage_state = 'purging'
                   RETURNING artifact_id""",
                {
                    "archive_receipt": Json(tombstone),
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact purge CAS conflict")
        return {
            "artifact_id": artifact_id,
            "storage_state": "purged",
            "revision": expected_revision + 1,
        }


__all__ = ["TraceArtifactPurgeMixin"]

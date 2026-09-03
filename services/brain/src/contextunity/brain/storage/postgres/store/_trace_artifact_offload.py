"""PostgreSQL archive and restore CAS for user-bound execution-trace artifacts."""

from __future__ import annotations

from abc import ABC

from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.trace_artifact_user_binding import require_row_artifact_user

from ._trace_artifact_rows import row_blobs
from .base import PostgresStoreBase
from .helpers import Json, fetch_all


class TraceArtifactOffloadMixin(PostgresStoreBase, ABC):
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
        async with await self.tenant_connection(tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s AND storage_state = 'hot'
                   FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact archive CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'archiving', revision = revision + 1
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s AND storage_state = 'hot'
                   RETURNING revision""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact archive CAS conflict")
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
        claim_revision = expected_revision + 1
        async with await self.tenant_connection(tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(claim_revision)s AND storage_state = 'archiving'
                     AND protected_envelope IS NOT NULL AND archive_receipt IS NULL
                   FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "claim_revision": claim_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact archive rollback CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'hot', revision = %(expected_revision)s
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(claim_revision)s AND storage_state = 'archiving'
                     AND protected_envelope IS NOT NULL AND archive_receipt IS NULL
                   RETURNING revision""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                    "claim_revision": claim_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact archive rollback CAS conflict")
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
        identity = receipt.identity
        async with await self.tenant_connection(identity.tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND content_digest = %(content_digest)s
                     AND revision = %(expected_revision)s
                     AND storage_state = 'archiving'
                   FOR UPDATE""",
                {
                    "tenant_id": identity.tenant_id,
                    "project_id": identity.project_id,
                    "artifact_id": str(receipt.artifact_id),
                    "content_digest": receipt.content_digest,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact archive CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, identity.user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET protected_envelope = NULL,
                       archive_receipt = %(archive_receipt)s,
                       storage_state = 'cold', revision = revision + 1,
                       updated_at = now()
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND content_digest = %(content_digest)s
                     AND revision = %(expected_revision)s
                     AND storage_state = 'archiving'
                   RETURNING revision""",
                {
                    "archive_receipt": Json(receipt.model_dump(mode="json")),
                    "tenant_id": identity.tenant_id,
                    "project_id": identity.project_id,
                    "artifact_id": str(receipt.artifact_id),
                    "content_digest": receipt.content_digest,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact archive CAS conflict")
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
        async with await self.tenant_connection(tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s AND storage_state = 'cold'
                   FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact restore CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET storage_state = 'restoring', revision = revision + 1,
                       updated_at = now()
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s AND storage_state = 'cold'
                   RETURNING revision""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact restore CAS conflict")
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
        identity = envelope.identity
        async with await self.tenant_connection(identity.tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND graph_run_id = %(graph_run_id)s
                     AND provider_attempt_id = %(provider_attempt_id)s
                     AND content_digest = %(content_digest)s
                     AND revision = %(expected_revision)s
                     AND storage_state = 'restoring' AND protected_envelope IS NULL
                   FOR UPDATE""",
                {
                    "tenant_id": identity.tenant_id,
                    "project_id": identity.project_id,
                    "artifact_id": str(envelope.artifact_id),
                    "graph_run_id": str(identity.graph_run_id),
                    "provider_attempt_id": str(identity.provider_attempt_id),
                    "content_digest": envelope.content_digest,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact restore staging CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, identity.user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET protected_envelope = %(protected_envelope)s,
                       revision = revision + 1, updated_at = now()
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND graph_run_id = %(graph_run_id)s
                     AND provider_attempt_id = %(provider_attempt_id)s
                     AND content_digest = %(content_digest)s
                     AND revision = %(expected_revision)s
                     AND storage_state = 'restoring' AND protected_envelope IS NULL
                   RETURNING revision""",
                {
                    "protected_envelope": Json(envelope.model_dump(mode="json")),
                    "tenant_id": identity.tenant_id,
                    "project_id": identity.project_id,
                    "artifact_id": str(envelope.artifact_id),
                    "graph_run_id": str(identity.graph_run_id),
                    "provider_attempt_id": str(identity.provider_attempt_id),
                    "content_digest": envelope.content_digest,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact restore staging CAS conflict")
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
        async with await self.tenant_connection(tenant_id) as conn:
            existing = await fetch_all(
                conn,
                """SELECT protected_envelope, archive_receipt FROM execution_trace_artifacts
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s
                     AND storage_state = 'restoring'
                     AND protected_envelope IS NOT NULL
                   FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if not existing:
                raise BrainValidationError("trace artifact restore completion CAS conflict")
            envelope_blob, receipt_blob = row_blobs(existing[0])
            require_row_artifact_user(envelope_blob, receipt_blob, user_id)
            updated = await fetch_all(
                conn,
                """UPDATE execution_trace_artifacts
                   SET archive_receipt = NULL, storage_state = 'hot',
                       revision = revision + 1, updated_at = now()
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND artifact_id = %(artifact_id)s
                     AND revision = %(expected_revision)s
                     AND storage_state = 'restoring'
                     AND protected_envelope IS NOT NULL
                   RETURNING revision""",
                {
                    "tenant_id": tenant_id,
                    "project_id": project_id,
                    "artifact_id": artifact_id,
                    "expected_revision": expected_revision,
                },
            )
            if len(updated) != 1:
                raise BrainValidationError("trace artifact restore completion CAS conflict")
        return {
            "artifact_id": artifact_id,
            "storage_state": "hot",
            "revision": expected_revision + 1,
        }


__all__ = ["TraceArtifactOffloadMixin"]

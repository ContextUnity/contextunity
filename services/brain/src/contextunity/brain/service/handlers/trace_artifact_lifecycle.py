"""Archive, restore, and purge handlers for execution-trace artifacts."""

from __future__ import annotations

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.narrowing import as_int
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ProtectedExecutionTraceArtifactEnvelope,
)

from ...core.exceptions import BrainValidationError
from ...payloads import (
    ArchiveExecutionTraceArtifactPayload,
    PurgeExecutionTraceArtifactPayload,
    RestoreExecutionTraceArtifactPayload,
)
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    validate_tenant_access,
    validate_token_for_write,
)
from .trace_artifact_auth import (
    require_trace_artifact_user,
    validate_trace_artifact_lifecycle_permission,
    validate_trace_artifact_project_binding,
)
from .trace_artifact_support import TraceArtifactSupportMixin


class TraceArtifactLifecycleHandlersMixin(TraceArtifactSupportMixin):
    """Offload, restore, and tombstone one user-bound artifact by CAS."""

    @grpc_error_handler
    async def ArchiveExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Offload one finalized artifact through Worker and commit cold state by CAS."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.TRACE_WRITE)
        validate_trace_artifact_lifecycle_permission(token)
        params = ArchiveExecutionTraceArtifactPayload.model_validate(unit.payload or {})
        validate_tenant_access(
            token,
            params.tenant_id,
            context,
            operation="write",
            record_kind="execution_trace_artifact",
        )
        validate_trace_artifact_project_binding(token, params.project_id)
        require_trace_artifact_user(token, params.user_id, context)
        _protector, profile = self._artifact_protector_and_profile(params.lifecycle_profile_id)
        if profile.offload_profile_id is None or self.trace_artifact_archive is None:
            raise BrainValidationError("trace artifact archive profile is unavailable")
        row = await self._get_user_bound_trace_artifact(
            token,
            context,
            tenant_id=params.tenant_id,
            project_id=params.project_id,
            user_id=params.user_id,
            artifact_id=str(params.artifact_id),
        )
        if row is None or row.get("lifecycle_profile_id") != params.lifecycle_profile_id:
            raise BrainValidationError("trace artifact archive binding mismatch")
        state = str(row.get("storage_state", ""))
        revision = as_int(row.get("revision"))
        if row.get("content_digest") == row.get("reservation_digest"):
            raise BrainValidationError("trace artifact is not finalized")
        if state == "cold" and revision == params.expected_revision + 2:
            receipt = ExecutionTraceArtifactArchiveReceipt.model_validate(
                row.get("archive_receipt")
            )
            if (
                receipt.identity.tenant_id != params.tenant_id
                or receipt.identity.project_id != params.project_id
                or receipt.artifact_id != params.artifact_id
                or receipt.content_digest != row.get("content_digest")
                or receipt.offload_profile_id != profile.offload_profile_id
                or receipt.source_revision != params.expected_revision
            ):
                raise BrainValidationError("trace artifact archive receipt mismatch")
            return make_response(
                payload={
                    "artifact_id": str(params.artifact_id),
                    "storage_state": "cold",
                    "revision": revision,
                },
                parent_unit=unit,
            )
        if state == "hot" and revision == params.expected_revision:
            begun = await self.storage.begin_archive_execution_trace_artifact(
                tenant_id=params.tenant_id,
                project_id=params.project_id,
                user_id=params.user_id,
                artifact_id=str(params.artifact_id),
                expected_revision=params.expected_revision,
            )
            revision = as_int(begun.get("revision"))
        elif state != "archiving" or revision != params.expected_revision + 1:
            raise BrainValidationError("trace artifact archive CAS conflict")
        claim_without_receipt = row.get("archive_receipt") is None
        try:
            protected = row.get("protected_envelope")
            if protected is None:
                raise BrainValidationError("trace artifact archive payload is unavailable")
            envelope = ProtectedExecutionTraceArtifactEnvelope.model_validate(protected)
            prior_receipt = row.get("archive_receipt")
            if prior_receipt is not None:
                receipt = ExecutionTraceArtifactArchiveReceipt.model_validate(prior_receipt)
                if (
                    receipt.identity != envelope.identity
                    or receipt.artifact_id != envelope.artifact_id
                    or receipt.content_digest != envelope.content_digest
                    or receipt.offload_profile_id != profile.offload_profile_id
                ):
                    raise BrainValidationError("trace artifact archive receipt mismatch")
            else:
                receipt = await self.trace_artifact_archive.archive(
                    envelope,
                    offload_profile_id=profile.offload_profile_id,
                    source_revision=params.expected_revision,
                )
        except BaseException:
            if claim_without_receipt:
                await self.storage.rollback_archive_execution_trace_artifact(
                    tenant_id=params.tenant_id,
                    project_id=params.project_id,
                    user_id=params.user_id,
                    artifact_id=str(params.artifact_id),
                    expected_revision=params.expected_revision,
                )
            raise
        archived = await self.storage.archive_execution_trace_artifact(
            receipt=receipt,
            expected_revision=revision,
        )
        return make_response(payload=archived, parent_unit=unit)

    @grpc_error_handler
    async def RestoreExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Restore one cold artifact through Worker with identity/digest CAS."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.TRACE_WRITE)
        validate_trace_artifact_lifecycle_permission(token)
        params = RestoreExecutionTraceArtifactPayload.model_validate(unit.payload or {})
        validate_tenant_access(
            token,
            params.tenant_id,
            context,
            operation="write",
            record_kind="execution_trace_artifact",
        )
        validate_trace_artifact_project_binding(token, params.project_id)
        require_trace_artifact_user(token, params.user_id, context)
        _protector, profile = self._artifact_protector_and_profile(params.lifecycle_profile_id)
        if profile.offload_profile_id is None or self.trace_artifact_archive is None:
            raise BrainValidationError("trace artifact archive profile is unavailable")
        row = await self._get_user_bound_trace_artifact(
            token,
            context,
            tenant_id=params.tenant_id,
            project_id=params.project_id,
            user_id=params.user_id,
            artifact_id=str(params.artifact_id),
        )
        if row is None or row.get("lifecycle_profile_id") != params.lifecycle_profile_id:
            raise BrainValidationError("trace artifact restore binding mismatch")
        state = str(row.get("storage_state", ""))
        revision = as_int(row.get("revision"))
        if state == "hot" and revision == params.expected_revision + 3:
            if row.get("archive_receipt") is not None:
                raise BrainValidationError("trace artifact restore authority conflict")
            return make_response(
                payload={
                    "artifact_id": str(params.artifact_id),
                    "storage_state": "hot",
                    "revision": revision,
                },
                parent_unit=unit,
            )
        if state == "cold" and revision == params.expected_revision:
            begun = await self.storage.begin_restore_execution_trace_artifact(
                tenant_id=params.tenant_id,
                project_id=params.project_id,
                user_id=params.user_id,
                artifact_id=str(params.artifact_id),
                expected_revision=params.expected_revision,
            )
            revision = as_int(begun.get("revision"))
        elif state != "restoring" or revision not in {
            params.expected_revision + 1,
            params.expected_revision + 2,
        }:
            raise BrainValidationError("trace artifact restore CAS conflict")
        receipt = ExecutionTraceArtifactArchiveReceipt.model_validate(row.get("archive_receipt"))
        if receipt.offload_profile_id != profile.offload_profile_id:
            raise BrainValidationError("trace artifact restore profile mismatch")
        if revision == params.expected_revision + 1:
            envelope = await self.trace_artifact_archive.restore(receipt)
            staged = await self.storage.stage_restore_execution_trace_artifact(
                envelope=envelope,
                expected_revision=revision,
            )
            revision = as_int(staged.get("revision"))
        else:
            ProtectedExecutionTraceArtifactEnvelope.model_validate(row.get("protected_envelope"))
        await self.trace_artifact_archive.purge(receipt)
        restored = await self.storage.complete_restore_execution_trace_artifact(
            tenant_id=params.tenant_id,
            project_id=params.project_id,
            user_id=params.user_id,
            artifact_id=str(params.artifact_id),
            expected_revision=revision,
        )
        return make_response(payload=restored, parent_unit=unit)

    @grpc_error_handler
    async def PurgeExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Apply one C0 lifecycle-profile CAS purge and preserve a tombstone."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.TRACE_WRITE)
        validate_trace_artifact_lifecycle_permission(token)
        params = PurgeExecutionTraceArtifactPayload.model_validate(unit.payload or {})
        validate_tenant_access(
            token,
            params.tenant_id,
            context,
            operation="write",
            record_kind="execution_trace_artifact",
        )
        validate_trace_artifact_project_binding(token, params.project_id)
        require_trace_artifact_user(token, params.user_id, context)
        _protector, profile = self._artifact_protector_and_profile(params.lifecycle_profile_id)
        row = await self._get_user_bound_trace_artifact(
            token,
            context,
            tenant_id=params.tenant_id,
            project_id=params.project_id,
            user_id=params.user_id,
            artifact_id=str(params.artifact_id),
        )
        if row is None or row.get("lifecycle_profile_id") != params.lifecycle_profile_id:
            raise BrainValidationError("trace artifact purge binding mismatch")
        state = str(row.get("storage_state", ""))
        revision = as_int(row.get("revision"))
        if state == "purged" and revision == params.expected_revision + 2:
            return make_response(
                payload={
                    "artifact_id": str(params.artifact_id),
                    "storage_state": "purged",
                    "revision": revision,
                },
                parent_unit=unit,
            )
        if state in {"hot", "cold"} and revision == params.expected_revision:
            begun = await self.storage.begin_purge_execution_trace_artifact(
                tenant_id=params.tenant_id,
                project_id=params.project_id,
                user_id=params.user_id,
                artifact_id=str(params.artifact_id),
                expected_revision=params.expected_revision,
                legal_hold=profile.legal_hold,
            )
            revision = as_int(begun.get("revision"))
        elif state != "purging" or revision != params.expected_revision + 1:
            raise BrainValidationError("trace artifact purge lifecycle conflict")
        archive_receipt_raw = row.get("archive_receipt")
        if archive_receipt_raw is not None:
            if self.trace_artifact_archive is None:
                raise BrainValidationError("trace artifact archive profile is unavailable")
            archive_receipt = ExecutionTraceArtifactArchiveReceipt.model_validate(
                archive_receipt_raw
            )
            await self.trace_artifact_archive.purge(archive_receipt)
        receipt = await self.storage.purge_execution_trace_artifact(
            tenant_id=params.tenant_id,
            project_id=params.project_id,
            user_id=params.user_id,
            artifact_id=str(params.artifact_id),
            expected_revision=revision,
            legal_hold=profile.legal_hold,
        )
        return make_response(payload=receipt, parent_unit=unit)


__all__ = ["TraceArtifactLifecycleHandlersMixin"]

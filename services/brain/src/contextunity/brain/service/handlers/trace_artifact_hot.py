"""Reserve, finalize, and authorized read for execution-trace artifacts."""

from __future__ import annotations

from base64 import b64decode
from binascii import Error as BinasciiError

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.narrowing import as_int
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ArtifactStorageState,
    ExecutionTraceArtifactRef,
    ModelIOContent,
    ProtectedExecutionTraceArtifactEnvelope,
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)

from ...core.exceptions import BrainValidationError
from ...payloads import (
    FinalizeExecutionTraceArtifactPayload,
    GetExecutionTraceArtifactPayload,
    ReserveExecutionTraceArtifactPayload,
)
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    validate_tenant_access,
    validate_token_for_read,
    validate_token_for_write,
)
from .trace_artifact_auth import (
    require_trace_artifact_user,
    validate_trace_artifact_project_binding,
)
from .trace_artifact_support import TraceArtifactSupportMixin, protected_plaintext


class TraceArtifactHotHandlersMixin(TraceArtifactSupportMixin):
    """Protect request reservation, CAS finalize, and user-bound reads."""

    @grpc_error_handler
    async def ReserveExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Protect and reserve provider-bound request content before model egress."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.TRACE_WRITE)
        params = ReserveExecutionTraceArtifactPayload.model_validate(unit.payload or {})
        validate_tenant_access(
            token,
            params.identity.tenant_id,
            context,
            operation="write",
            record_kind="execution_trace_artifact",
        )
        validate_trace_artifact_project_binding(token, params.identity.project_id)
        require_trace_artifact_user(token, params.identity.user_id, context)
        protector, _profile = self._artifact_protector_and_profile(params.lifecycle_profile_id)
        request_bytes = sum(part.byte_count for part in params.request_parts)
        settings = self.trace_artifact_settings
        if (
            len(params.request_parts) > settings.max_parts
            or any(part.byte_count > settings.max_part_bytes for part in params.request_parts)
            or request_bytes > settings.max_total_bytes
        ):
            raise BrainValidationError("trace artifact request exceeds the C0 payload ceiling")
        protection_request = ProtectExecutionTraceArtifactRequest(
            purpose="execution_trace_artifact/model_io",
            identity=params.identity,
            artifact_id=params.artifact_id,
            plaintext_b64=protected_plaintext(params.model_dump(mode="json")),
        )
        envelope = await protector.protect(protection_request)
        receipt = await self.storage.reserve_execution_trace_artifact(
            envelope=envelope,
            lifecycle_profile_id=params.lifecycle_profile_id,
            request_bytes=request_bytes,
        )
        return make_response(payload=receipt, parent_unit=unit)

    @grpc_error_handler
    async def FinalizeExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Finalize one visible model response through protected CAS storage."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.TRACE_WRITE)
        params = FinalizeExecutionTraceArtifactPayload.model_validate(unit.payload or {})
        validate_tenant_access(
            token,
            params.identity.tenant_id,
            context,
            operation="write",
            record_kind="execution_trace_artifact",
        )
        validate_trace_artifact_project_binding(token, params.identity.project_id)
        require_trace_artifact_user(token, params.identity.user_id, context)
        row = await self._get_user_bound_trace_artifact(
            token,
            context,
            tenant_id=params.identity.tenant_id,
            project_id=params.identity.project_id,
            user_id=params.identity.user_id,
            artifact_id=str(params.artifact_id),
        )
        if row is None or row.get("protected_envelope") is None:
            raise BrainValidationError("trace artifact reservation is missing")
        revision = as_int(row.get("revision"))
        if str(row.get("storage_state", "")) != "hot" or revision not in {1, 2}:
            raise BrainValidationError("trace artifact finalize lifecycle conflict")
        if revision == 2 and params.expected_revision != 1:
            raise BrainValidationError("trace artifact finalize CAS conflict")
        lifecycle_profile_id = str(row.get("lifecycle_profile_id", ""))
        protector, _profile = self._artifact_protector_and_profile(lifecycle_profile_id)
        envelope = ProtectedExecutionTraceArtifactEnvelope.model_validate(row["protected_envelope"])
        recovered = await protector.unprotect(
            UnprotectExecutionTraceArtifactRequest(envelope=envelope)
        )
        try:
            protected_wire = b64decode(recovered.plaintext_b64, validate=True)
            if revision == 1:
                reserve = ReserveExecutionTraceArtifactPayload.model_validate_json(protected_wire)
                if reserve.identity != params.identity or reserve.artifact_id != params.artifact_id:
                    raise BrainValidationError("trace artifact finalize binding mismatch")
                request_parts = reserve.request_parts
                content = ModelIOContent(
                    request_parts=request_parts,
                    response_parts=params.response_parts,
                    provider_status=params.provider_status,
                )
            else:
                content = ModelIOContent.model_validate_json(protected_wire)
                request_parts = content.request_parts
                if (
                    content.response_parts != params.response_parts
                    or content.provider_status != params.provider_status
                ):
                    raise BrainValidationError("conflicting trace artifact finalization")
        except (BinasciiError, ValueError) as exc:
            raise BrainValidationError("protected trace artifact content is malformed") from exc
        response_bytes = sum(part.byte_count for part in params.response_parts)
        settings = self.trace_artifact_settings
        if (
            len(params.response_parts) + len(request_parts) > settings.max_parts
            or any(part.byte_count > settings.max_part_bytes for part in params.response_parts)
            or sum(part.byte_count for part in request_parts) + response_bytes
            > settings.max_total_bytes
        ):
            raise BrainValidationError("trace artifact response exceeds the C0 payload ceiling")
        terminal_envelope = envelope
        if revision == 1:
            terminal_envelope = await protector.protect(
                ProtectExecutionTraceArtifactRequest(
                    purpose="execution_trace_artifact/model_io",
                    identity=params.identity,
                    artifact_id=params.artifact_id,
                    plaintext_b64=protected_plaintext(content.model_dump(mode="json")),
                )
            )
        receipt = await self.storage.finalize_execution_trace_artifact(
            envelope=terminal_envelope,
            expected_revision=params.expected_revision,
            request_bytes=sum(part.byte_count for part in request_parts),
            response_bytes=response_bytes,
        )
        storage_state_raw = receipt.get("storage_state")
        if not isinstance(storage_state_raw, str) or storage_state_raw != "hot":
            raise BrainValidationError("trace artifact finalize returned invalid state")
        storage_state: ArtifactStorageState = storage_state_raw
        artifact_ref = ExecutionTraceArtifactRef(
            artifact_id=params.artifact_id,
            identity=params.identity,
            capture_state="captured",
            storage_state=storage_state,
            content_digest=terminal_envelope.content_digest,
            request_bytes=sum(part.byte_count for part in request_parts),
            response_bytes=response_bytes,
        )
        return make_response(
            payload={**receipt, "artifact_ref": artifact_ref.model_dump(mode="json")},
            parent_unit=unit,
        )

    @grpc_error_handler
    async def GetExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Authorize, unprotect and return one bounded model-attempt detail."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.TRACE_READ)
        if token is None or not token.has_permission(Permissions.TRACE_ARTIFACT_READ):
            raise SecurityError(msg="Trace artifact protected-read permission denied")
        params = GetExecutionTraceArtifactPayload.model_validate(unit.payload or {})
        validate_tenant_access(token, params.tenant_id, context)
        validate_trace_artifact_project_binding(token, params.project_id, allow_platform=True)
        require_trace_artifact_user(token, params.user_id, context)
        row = await self._get_user_bound_trace_artifact(
            token,
            context,
            tenant_id=params.tenant_id,
            project_id=params.project_id,
            user_id=params.user_id,
            artifact_id=str(params.artifact_id),
        )
        if row is None:
            raise BrainValidationError("trace artifact was not found")
        safe = {
            key: value
            for key, value in row.items()
            if key not in {"protected_envelope", "archive_receipt", "reservation_digest"}
        }
        if row.get("storage_state") != "hot":
            return make_response(payload=safe, parent_unit=unit)
        protected = row.get("protected_envelope")
        if protected is None:
            raise BrainValidationError("trace artifact protected payload is unavailable")
        protector, _profile = self._artifact_protector_and_profile(
            str(row.get("lifecycle_profile_id", ""))
        )
        envelope = ProtectedExecutionTraceArtifactEnvelope.model_validate(protected)
        recovered = await protector.unprotect(
            UnprotectExecutionTraceArtifactRequest(envelope=envelope)
        )
        try:
            plaintext = b64decode(recovered.plaintext_b64, validate=True)
            if as_int(row.get("revision")) == 1:
                reservation = ReserveExecutionTraceArtifactPayload.model_validate_json(plaintext)
                detail = {
                    "reservation": {
                        "request_parts": [
                            part.model_dump(mode="json") for part in reservation.request_parts
                        ]
                    }
                }
            else:
                content = ModelIOContent.model_validate_json(plaintext)
                detail = {"content": content.model_dump(mode="json")}
        except (BinasciiError, ValueError) as exc:
            raise BrainValidationError("protected trace artifact content is malformed") from exc
        return make_response(payload={**safe, **detail}, parent_unit=unit)


__all__ = ["TraceArtifactHotHandlersMixin"]

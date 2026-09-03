"""Gateway-owned protected model-I/O capture observer."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.exceptions import SecurityError
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactFinalizationReceipt,
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
    ExecutionTraceArtifactReservationReceipt,
    ModelIOContentPart,
)

from contextunity.router.modules.observability.external_telemetry import (
    SafeModelIOMessage,
    SafeModelIOProjection,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity
from contextunity.router.modules.observability.run_recorder_port import RunRecorder

from .invocation_gateway import (
    FallbackProviderAttemptObserver,
    InvocationAttempt,
    ModelInvocationObserver,
    RequiredModelInvocationObserver,
    SafeModelTelemetryRecord,
)
from .types import ModelRequest, ModelResponse, TextPart

_SECRET_PATTERN = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._~+/=-]{8,}|"
    r"(?:api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*\S{4,}|"
    r"-----BEGIN(?: [A-Z0-9]+)? PRIVATE KEY-----|"
    r"(?:sk-(?:proj-|ant-)?|gh[pousr]_|github_pat_|AIza)[A-Za-z0-9_-]{16,}|"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}|"
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})"
)
_PII_PATTERN = re.compile(
    r"(?i)([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|"
    r"\+?\d[\d ()-]{7,}\d|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b|"
    r"\b\d{3}-\d{2}-\d{4}\b|"
    r"\b(?:\d[ -]*?){13,19}\b)"
)


@dataclass(frozen=True, slots=True)
class ModelIOCaptureSelection:
    """Once-per-run project narrowing of C0 protected-capture ceilings."""

    capture: Literal["disabled", "brain_protected"] = "disabled"
    failure_policy: Literal["required", "best_effort"] = "required"
    lifecycle_profile_id: str = "trace-artifacts-standard"
    available: bool = False
    max_part_bytes: int = 65_536
    max_total_bytes: int = 262_144
    max_parts: int = 64
    external_projection: Literal["none", "redacted"] = "none"
    max_projection_bytes: int = 32_768


@dataclass(frozen=True, slots=True)
class _PendingArtifact:
    identity: ExecutionTraceArtifactIdentity
    artifact_id: UUID
    revision: int | None
    request_bytes: int
    request_parts: tuple[ModelIOContentPart, ...] = ()
    unavailable_ref: ExecutionTraceArtifactRef | None = None


class ModelIOProjectionBuffer:
    """Request-scoped ephemeral redacted projections consumed after Brain persistence."""

    def __init__(self) -> None:
        self._items: dict[str, SafeModelIOProjection] = {}

    def put(self, projection: SafeModelIOProjection) -> None:
        existing = self._items.get(projection.attempt_id)
        if existing is not None and existing != projection:
            raise SecurityError("conflicting external model-I/O projection")
        self._items[projection.attempt_id] = projection

    def snapshot(self) -> dict[str, SafeModelIOProjection]:
        return dict(self._items)


class ModelIOArtifactClient(Protocol):
    async def reserve_execution_trace_artifact(
        self,
        *,
        identity: ExecutionTraceArtifactIdentity,
        artifact_id: UUID,
        lifecycle_profile_id: str,
        request_parts: list[ModelIOContentPart],
    ) -> ExecutionTraceArtifactReservationReceipt: ...

    async def finalize_execution_trace_artifact(
        self,
        *,
        identity: ExecutionTraceArtifactIdentity,
        artifact_id: UUID,
        expected_revision: int,
        provider_status: Literal["succeeded", "failed", "cancelled"],
        response_parts: list[ModelIOContentPart],
    ) -> ExecutionTraceArtifactFinalizationReceipt: ...


class BrainProtectedModelIOObserver(
    ModelInvocationObserver,
    RequiredModelInvocationObserver,
    FallbackProviderAttemptObserver,
):
    """Reserve before provider egress and finalize visible output exactly once."""

    def __init__(
        self,
        *,
        identity: ExecutionIdentity,
        recorder: RunRecorder,
        client: ModelIOArtifactClient,
        selection: ModelIOCaptureSelection,
        projection_buffer: ModelIOProjectionBuffer | None = None,
    ) -> None:
        if selection.capture != "brain_protected":
            raise ValueError("protected model-I/O observer requires enabled capture")
        self._identity = identity
        self._recorder = recorder
        self._client = client
        self._selection = selection
        self._projection_buffer = projection_buffer
        self._pending: dict[UUID, _PendingArtifact] = {}

    @property
    def fail_closed(self) -> bool:
        return self._selection.failure_policy == "required"

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        return self

    def _artifact_identity(self, attempt: InvocationAttempt) -> ExecutionTraceArtifactIdentity:
        return ExecutionTraceArtifactIdentity(
            tenant_id=self._identity.tenant_id,
            project_id=self._identity.project_id,
            user_id=self._identity.principal_id,
            trace_id=self._identity.trace_id,
            graph_run_id=self._identity.run_id,
            invocation_id=attempt.invocation_id,
            provider_attempt_id=attempt.attempt_id,
            artifact_kind="model_io",
        )

    @staticmethod
    def _artifact_id(identity: ExecutionTraceArtifactIdentity) -> UUID:
        return uuid5(
            NAMESPACE_URL,
            ":".join(
                (
                    identity.tenant_id,
                    identity.project_id,
                    identity.user_id,
                    str(identity.graph_run_id),
                    str(identity.provider_attempt_id),
                    identity.artifact_kind,
                )
            ),
        )

    def _part(
        self,
        *,
        sequence: int,
        channel: str,
        content: str,
        content_kind: Literal[
            "text", "json", "tool_schema", "tool_arguments", "tool_result"
        ] = "text",
    ) -> ModelIOContentPart:
        if _SECRET_PATTERN.search(content):
            raise SecurityError("model I/O capture rejected secret-like content")
        byte_count = len(content.encode("utf-8"))
        if byte_count > self._selection.max_part_bytes:
            raise SecurityError("model I/O capture part exceeds the C0 ceiling")
        if channel not in {"system", "user", "assistant", "tool"}:
            raise SecurityError("model I/O capture channel is unsupported")
        resolved_channel: Literal["system", "user", "assistant", "tool"]
        if channel == "system":
            resolved_channel = "system"
        elif channel == "assistant":
            resolved_channel = "assistant"
        elif channel == "tool":
            resolved_channel = "tool"
        else:
            resolved_channel = "user"
        return ModelIOContentPart(
            sequence=sequence,
            channel=resolved_channel,
            content_kind=content_kind,
            mime_type="text/plain" if content_kind == "text" else "application/json",
            content=content,
            byte_count=byte_count,
        )

    def _request_parts(self, request: ModelRequest) -> list[ModelIOContentPart]:
        parts: list[ModelIOContentPart] = []
        if request.system is not None:
            parts.append(self._part(sequence=0, channel="system", content=request.system))
        for item in request.parts:
            if not isinstance(item, TextPart):
                raise SecurityError("binary model I/O capture is not supported")
            parts.append(self._part(sequence=len(parts), channel=item.role, content=item.text))
        if not parts or len(parts) > self._selection.max_parts:
            raise SecurityError("model I/O capture part count is invalid")
        if sum(part.byte_count for part in parts) > self._selection.max_total_bytes:
            raise SecurityError("model I/O capture request exceeds the C0 ceiling")
        return parts

    @staticmethod
    def _redacted_message(part: ModelIOContentPart) -> SafeModelIOMessage:
        content = _SECRET_PATTERN.sub("[redacted]", part.content)
        content = _PII_PATTERN.sub("[redacted]", content)
        if len(content) > 8192:
            content = content[:8179] + "[truncated]"
        content_kind: Literal["text", "tool_arguments"] = (
            "tool_arguments" if part.content_kind == "tool_arguments" else "text"
        )
        return SafeModelIOMessage(
            role=part.channel,
            content_kind=content_kind,
            content=content,
        )

    def _project_external(
        self,
        *,
        attempt_id: UUID,
        request_parts: tuple[ModelIOContentPart, ...],
        response_parts: list[ModelIOContentPart],
    ) -> None:
        if self._selection.external_projection != "redacted" or self._projection_buffer is None:
            return
        projection = SafeModelIOProjection(
            attempt_id=str(attempt_id),
            redaction_policy_version="contextunity.model-io-external-redaction/v1",
            request=tuple(self._redacted_message(part) for part in request_parts),
            response=tuple(self._redacted_message(part) for part in response_parts),
        )
        projected_bytes = sum(
            len(message.content.encode("utf-8"))
            for message in (*projection.request, *projection.response)
        )
        if projected_bytes > self._selection.max_projection_bytes:
            return
        self._projection_buffer.put(projection)

    def _unavailable(
        self, identity: ExecutionTraceArtifactIdentity, artifact_id: UUID
    ) -> ExecutionTraceArtifactRef:
        return ExecutionTraceArtifactRef(
            artifact_id=artifact_id,
            identity=identity,
            capture_state="unavailable",
            storage_state="purged",
            content_digest=None,
            request_bytes=0,
            response_bytes=0,
        )

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        self._recorder.record_model_start(
            attempt.attempt_id,
            operation_name=attempt.model_key,
            parent_attempt_id=attempt.parent_attempt_id,
            guidance_evidence=attempt.guidance_evidence,
        )
        identity = self._artifact_identity(attempt)
        artifact_id = self._artifact_id(identity)
        if not self._selection.available:
            unavailable = self._unavailable(identity, artifact_id)
            self._pending[attempt.attempt_id] = _PendingArtifact(
                identity=identity,
                artifact_id=artifact_id,
                revision=None,
                request_bytes=0,
                unavailable_ref=unavailable,
            )
            return
        try:
            parts = self._request_parts(request)
            receipt = await self._client.reserve_execution_trace_artifact(
                identity=identity,
                artifact_id=artifact_id,
                lifecycle_profile_id=self._selection.lifecycle_profile_id,
                request_parts=parts,
            )
            self._pending[attempt.attempt_id] = _PendingArtifact(
                identity=identity,
                artifact_id=artifact_id,
                revision=receipt.revision,
                request_bytes=sum(part.byte_count for part in parts),
                request_parts=tuple(parts),
            )
        except Exception:  # graceful-degrade: best-effort capture records no raw error
            unavailable = self._unavailable(identity, artifact_id)
            self._pending[attempt.attempt_id] = _PendingArtifact(
                identity=identity,
                artifact_id=artifact_id,
                revision=None,
                request_bytes=0,
                unavailable_ref=unavailable,
            )
            if self.fail_closed:
                self._recorder.record_model_artifact(
                    attempt.attempt_id,
                    artifact_ref=unavailable,
                )
                self._recorder.record_model_end(
                    attempt.attempt_id,
                    status="failed",
                    error_code="capture_unavailable",
                )
                raise

    def _record_end(
        self,
        record: SafeModelTelemetryRecord,
        *,
        status: Literal["succeeded", "failed", "cancelled"] | None = None,
        error_code: str | None = None,
    ) -> None:
        logical = record.record_scope == "logical_invocation"
        self._recorder.record_model_end(
            record.attempt_id,
            status=status or record.status,
            input_tokens=0 if logical else record.input_tokens,
            output_tokens=0 if logical else record.output_tokens,
            cost_micros=0 if logical else record.cost_micros,
            provider_details=None if logical else record.provider_details,
            error_code=error_code if error_code is not None else record.error_code,
        )

    async def _finalize(
        self,
        record: SafeModelTelemetryRecord,
        *,
        response: ModelResponse | None,
    ) -> None:
        pending = self._pending.pop(record.attempt_id, None)
        if pending is None:
            if self.fail_closed:
                self._record_end(
                    record,
                    status="failed",
                    error_code="capture_evidence_missing",
                )
                raise SecurityError("model I/O capture reservation evidence is missing")
            self._record_end(record)
            return
        if pending.unavailable_ref is not None:
            self._recorder.record_model_artifact(
                record.attempt_id,
                artifact_ref=pending.unavailable_ref,
            )
            self._record_end(record)
            return
        if pending.revision is None:
            raise SecurityError("model I/O capture reservation revision is missing")
        response_parts: list[ModelIOContentPart] = []
        if response is not None:
            response_parts.append(
                self._part(sequence=0, channel="assistant", content=response.text)
            )
            for call in response.visible_tool_calls:
                content = json_dumps(
                    {
                        "call_id": call.call_id,
                        "name": call.name,
                        "arguments": call.arguments,
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                )
                response_parts.append(
                    self._part(
                        sequence=len(response_parts),
                        channel="assistant",
                        content=content,
                        content_kind="tool_arguments",
                    )
                )
        try:
            receipt = await self._client.finalize_execution_trace_artifact(
                identity=pending.identity,
                artifact_id=pending.artifact_id,
                expected_revision=pending.revision,
                provider_status=record.status,
                response_parts=response_parts,
            )
            self._recorder.record_model_artifact(
                record.attempt_id,
                artifact_ref=receipt.artifact_ref,
            )
            self._project_external(
                attempt_id=record.attempt_id,
                request_parts=pending.request_parts,
                response_parts=response_parts,
            )
            self._record_end(record)
        except Exception:  # graceful-degrade: best-effort capture records no raw error
            unavailable = self._unavailable(pending.identity, pending.artifact_id)
            self._recorder.record_model_artifact(
                record.attempt_id,
                artifact_ref=unavailable,
            )
            if self.fail_closed:
                self._record_end(
                    record,
                    status="failed",
                    error_code="capture_finalize_failed",
                )
                raise
            self._record_end(record)

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        await self._finalize(record, response=response)

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        await self._finalize(record, response=None)


__all__ = [
    "BrainProtectedModelIOObserver",
    "ModelIOArtifactClient",
    "ModelIOCaptureSelection",
    "ModelIOProjectionBuffer",
]

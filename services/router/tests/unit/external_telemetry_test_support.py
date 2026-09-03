"""Typed model-I/O projection fixture for external telemetry tests."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactFinalizationReceipt,
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
    ExecutionTraceArtifactReservationReceipt,
    ModelIOContentPart,
)

from contextunity.router.modules.models.invocation_gateway import (
    InvocationAttempt,
    SafeModelTelemetryRecord,
)
from contextunity.router.modules.models.model_io_capture import (
    BrainProtectedModelIOObserver,
    ModelIOCaptureSelection,
    ModelIOProjectionBuffer,
)
from contextunity.router.modules.models.types import (
    ModelRequest,
    ModelResponse,
    ProviderInfo,
    TextPart,
)
from contextunity.router.modules.observability.external_telemetry import SafeModelIOProjection
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder

RAW_PROMPT_CANARY = "Please email person@example.com about the private report."
RAW_RESPONSE_CANARY = "The private report was sent to person@example.com."
MODEL_ATTEMPT_ID = "10000000-0000-4000-8000-000000000005"


class ProjectionArtifactClient:
    """Fake only the protected-artifact Brain boundary used by the observer."""

    async def reserve_execution_trace_artifact(
        self,
        *,
        identity: ExecutionTraceArtifactIdentity,
        artifact_id: UUID,
        lifecycle_profile_id: str,
        request_parts: list[ModelIOContentPart],
    ) -> ExecutionTraceArtifactReservationReceipt:
        _ = identity, lifecycle_profile_id, request_parts
        return ExecutionTraceArtifactReservationReceipt(
            artifact_id=artifact_id,
            content_digest="hmac-sha256:" + "a" * 64,
            revision=1,
            outcome="created",
        )

    async def finalize_execution_trace_artifact(
        self,
        *,
        identity: ExecutionTraceArtifactIdentity,
        artifact_id: UUID,
        expected_revision: int,
        provider_status: Literal["succeeded", "failed", "cancelled"],
        response_parts: list[ModelIOContentPart],
    ) -> ExecutionTraceArtifactFinalizationReceipt:
        _ = expected_revision, provider_status
        return ExecutionTraceArtifactFinalizationReceipt(
            artifact_id=artifact_id,
            content_digest="hmac-sha256:" + "b" * 64,
            revision=2,
            outcome="finalized",
            artifact_ref=ExecutionTraceArtifactRef(
                artifact_id=artifact_id,
                identity=identity,
                capture_state="captured",
                storage_state="hot",
                content_digest="hmac-sha256:" + "b" * 64,
                request_bytes=1,
                response_bytes=sum(part.byte_count for part in response_parts),
            ),
        )


async def redacted_model_io_projection() -> SafeModelIOProjection:
    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="user-a",
        project_id="project-a",
        graph_id="main",
        run_id=UUID("10000000-0000-4000-8000-000000000002"),
        trace_id=UUID("10000000-0000-4000-8000-000000000001"),
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=identity.run_id, trace_id=identity.trace_id),
    )
    buffer = ModelIOProjectionBuffer()
    observer = BrainProtectedModelIOObserver(
        identity=identity,
        recorder=recorder,
        client=ProjectionArtifactClient(),
        selection=ModelIOCaptureSelection(
            capture="brain_protected",
            available=True,
            external_projection="redacted",
        ),
        projection_buffer=buffer,
    )
    attempt = InvocationAttempt(
        invocation_id=UUID("10000000-0000-4000-8000-000000000003"),
        attempt_id=UUID(MODEL_ATTEMPT_ID),
        operation="generate",
        model_key="openai/gpt-test",
    )
    await observer.on_started(attempt, ModelRequest(parts=[TextPart(text=RAW_PROMPT_CANARY)]))
    await observer.on_succeeded(
        SafeModelTelemetryRecord(
            invocation_id=attempt.invocation_id,
            attempt_id=attempt.attempt_id,
            operation="generate",
            status="succeeded",
            model_key="openai/gpt-test",
            provider="openai",
            model_name="gpt-test",
            input_tokens=3,
            output_tokens=2,
            total_tokens=5,
            cost_micros=1,
        ),
        ModelResponse(
            text=RAW_RESPONSE_CANARY,
            raw_provider=ProviderInfo(
                provider="openai",
                model_name="gpt-test",
                model_key="openai/gpt-test",
            ),
        ),
    )
    projection = buffer.snapshot().get(MODEL_ATTEMPT_ID)
    assert projection is not None
    return projection


__all__ = [
    "MODEL_ATTEMPT_ID",
    "ProjectionArtifactClient",
    "RAW_PROMPT_CANARY",
    "RAW_RESPONSE_CANARY",
    "redacted_model_io_projection",
]

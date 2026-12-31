from __future__ import annotations

from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.exceptions import SecurityError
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
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
    TerminalReason,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder


class FakeArtifactClient:
    def __init__(self) -> None:
        self.reserved: list[list[ModelIOContentPart]] = []
        self.finalized: list[list[ModelIOContentPart]] = []

    async def reserve_execution_trace_artifact(
        self,
        *,
        identity: ExecutionTraceArtifactIdentity,
        artifact_id: UUID,
        lifecycle_profile_id: str,
        request_parts: list[ModelIOContentPart],
    ) -> ExecutionTraceArtifactReservationReceipt:
        _ = identity, lifecycle_profile_id
        self.reserved.append(request_parts)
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
        self.finalized.append(response_parts)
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
                request_bytes=5,
                response_bytes=sum(part.byte_count for part in response_parts),
            ),
        )


def build_runtime():
    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="agent-a",
        project_id="project-a",
        graph_id="graph-a",
        run_id=uuid4(),
        trace_id=uuid4(),
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=identity.run_id, trace_id=identity.trace_id),
    )
    return identity, recorder


def build_attempt() -> InvocationAttempt:
    return InvocationAttempt(
        invocation_id=uuid4(),
        attempt_id=uuid4(),
        operation="generate",
        model_key="openai/test",
    )


def build_record(attempt: InvocationAttempt) -> SafeModelTelemetryRecord:
    return SafeModelTelemetryRecord(
        invocation_id=attempt.invocation_id,
        attempt_id=attempt.attempt_id,
        operation="generate",
        status="succeeded",
        model_key="openai/test",
        provider="openai",
        model_name="test",
        input_tokens=1,
        output_tokens=1,
        total_tokens=2,
        cost_micros=1,
    )


@pytest.mark.asyncio
async def test_capture_reserves_before_response_and_attaches_terminal_ref() -> None:
    identity, recorder = build_runtime()
    client = FakeArtifactClient()
    observer = BrainProtectedModelIOObserver(
        identity=identity,
        recorder=recorder,
        client=client,
        selection=ModelIOCaptureSelection(
            capture="brain_protected",
            available=True,
        ),
    )
    attempt = build_attempt()

    await observer.on_started(
        attempt,
        ModelRequest(parts=[TextPart(text="hello")], system="trusted system"),
    )
    assert len(client.reserved) == 1
    await observer.on_succeeded(
        build_record(attempt),
        ModelResponse(
            text="world",
            raw_provider=ProviderInfo(
                provider="openai", model_name="test", model_key="openai/test"
            ),
        ),
    )

    snapshot = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
        duration_ms=1,
    )
    assert snapshot.steps[0].artifact_ref is not None
    assert snapshot.steps[0].artifact_ref.capture_state == "captured"
    assert client.finalized[0][0].content == "world"


@pytest.mark.asyncio
async def test_redacted_external_projection_removes_pii_after_brain_finalize() -> None:
    identity, recorder = build_runtime()
    client = FakeArtifactClient()
    buffer = ModelIOProjectionBuffer()
    observer = BrainProtectedModelIOObserver(
        identity=identity,
        recorder=recorder,
        client=client,
        selection=ModelIOCaptureSelection(
            capture="brain_protected",
            available=True,
            external_projection="redacted",
        ),
        projection_buffer=buffer,
    )
    attempt = build_attempt()

    await observer.on_started(
        attempt,
        ModelRequest(parts=[TextPart(text="email me at person@example.com")]),
    )
    await observer.on_succeeded(
        build_record(attempt),
        ModelResponse(
            text="call +1 202 555 0147 from 192.168.1.10 or card 4111 1111 1111 1111",
            raw_provider=ProviderInfo(
                provider="openai",
                model_name="test",
                model_key="openai/test",
            ),
        ),
    )

    projection = buffer.snapshot()[str(attempt.attempt_id)]
    assert projection.model_dump(mode="json") == {
        "attempt_id": str(attempt.attempt_id),
        "redaction_policy_version": "contextunity.model-io-external-redaction/v1",
        "request": [
            {
                "role": "user",
                "content_kind": "text",
                "content": "email me at [redacted]",
            }
        ],
        "response": [
            {
                "role": "assistant",
                "content_kind": "text",
                "content": "call [redacted] from [redacted] or card [redacted]",
            }
        ],
    }


@pytest.mark.asyncio
async def test_external_projection_over_profile_budget_is_omitted() -> None:
    identity, recorder = build_runtime()
    buffer = ModelIOProjectionBuffer()
    observer = BrainProtectedModelIOObserver(
        identity=identity,
        recorder=recorder,
        client=FakeArtifactClient(),
        selection=ModelIOCaptureSelection(
            capture="brain_protected",
            available=True,
            external_projection="redacted",
            max_projection_bytes=4,
        ),
        projection_buffer=buffer,
    )
    attempt = build_attempt()

    await observer.on_started(attempt, ModelRequest(parts=[TextPart(text="hello")]))
    await observer.on_succeeded(
        build_record(attempt),
        ModelResponse(
            text="world",
            raw_provider=ProviderInfo(
                provider="openai",
                model_name="test",
                model_key="openai/test",
            ),
        ),
    )

    assert buffer.snapshot() == {}


@pytest.mark.parametrize(
    "secret_text",
    [
        "api_key=super-secret-value",
        "sk-proj-abcdefghijklmnopqrstuvwx",
        "AKIAABCDEFGHIJKLMNOP",
        "eyJabcdefgh.ijklmnop.qrstuvwx",
        "-----BEGIN PRIVATE KEY-----",
    ],
)
@pytest.mark.asyncio
async def test_required_secret_rejection_fails_before_client_and_closes_attempt(
    secret_text: str,
) -> None:
    identity, recorder = build_runtime()
    client = FakeArtifactClient()
    observer = BrainProtectedModelIOObserver(
        identity=identity,
        recorder=recorder,
        client=client,
        selection=ModelIOCaptureSelection(
            capture="brain_protected",
            failure_policy="required",
            available=True,
        ),
    )
    attempt = build_attempt()

    with pytest.raises(SecurityError, match="secret-like"):
        await observer.on_started(
            attempt,
            ModelRequest(parts=[TextPart(text=secret_text)]),
        )

    assert client.reserved == []
    snapshot = recorder.close(
        terminal_status="failed",
        terminal_reason=TerminalReason.FAILED,
        duration_ms=1,
    )
    assert snapshot.steps[0].status == "failed"
    assert snapshot.steps[0].artifact_ref is not None
    assert snapshot.steps[0].artifact_ref.capture_state == "unavailable"


pytestmark = pytest.mark.ordinary

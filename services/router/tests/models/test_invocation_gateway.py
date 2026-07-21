"""Tests for the Router-owned model invocation gateway."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from contextunity.core.faults import FaultClass
from contextunity.core.manifest.router import RetryPolicy
from langchain_core.runnables.config import RunnableConfig
from pydantic import ValidationError

from contextunity.router.core.config import (
    AgenticGuidanceSettings,
    RouterConfig,
    get_core_config,
    set_core_config,
)
from contextunity.router.cortex.compiler.node_executors.telemetry import model_telemetry
from contextunity.router.modules.models import runtime_gateway
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.invocation_gateway import (
    CompositeModelInvocationObserver,
    InvocationAttempt,
    ModelInvocationContext,
    ModelInvocationGateway,
    ModelInvocationObserver,
    RunRecorderModelInvocationObserver,
    SafeModelTelemetryRecord,
    ToolBoundModelAdapter,
)
from contextunity.router.modules.models.registry import FallbackModel
from contextunity.router.modules.models.runtime_gateway import RuntimeModelInvocationUdbObserver
from contextunity.router.modules.models.types import (
    ErrorEvent,
    FinalTextEvent,
    ModelError,
    ModelQuotaExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
)
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
    TerminalReason,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder

_DEFAULT_CONTEXT = ModelInvocationContext.graph_llm_node()


def _gateway(
    observer: ModelInvocationObserver | None = None,
    *,
    registration_hash: EvidenceHash | None = None,
) -> ModelInvocationGateway:
    return ModelInvocationGateway(
        AgenticGuidancePolicy(default_agentic_guidance_release()),
        observer,
        registration_hash=registration_hash,
    )


class StubLLM(BaseLLM):
    """One fixed provider response for gateway tests."""

    def __init__(self) -> None:
        super().__init__(provider="test", model_name="gateway")
        self.calls = 0
        self.requests: list[ModelRequest] = []

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.calls += 1
        self.requests.append(request)
        return ModelResponse(
            text="raw provider response",
            usage=UsageStats(
                input_tokens=11,
                output_tokens=7,
                total_tokens=18,
                total_cost=0.000021,
            ),
            raw_provider=ProviderInfo(
                provider="test",
                model_name="gateway",
                model_key="test/gateway",
            ),
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        yield FinalTextEvent(text="raw provider response")


class CapturingObserver(ModelInvocationObserver):
    """Records the gateway observer contract without a callback backend."""

    def __init__(self) -> None:
        self.started: list[InvocationAttempt] = []
        self.succeeded: list[SafeModelTelemetryRecord] = []
        self.failed: list[SafeModelTelemetryRecord] = []

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        self.started.append(attempt)

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        self.succeeded.append(record)

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        self.failed.append(record)

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Capture the child attempts needed by fallback-lineage assertions."""
        return self


class StreamingStubLLM(StubLLM):
    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request
        yield TextDeltaEvent(delta="raw provider response")
        yield UsageEvent(
            usage=UsageStats(
                input_tokens=3,
                output_tokens=2,
                total_tokens=5,
                total_cost=0.000009,
            )
        )


class ToolBoundStubAdapter(ToolBoundModelAdapter):
    @property
    def model_key(self) -> str:
        return "test/tool-bound"

    @property
    def provider_info(self) -> ProviderInfo:
        return ProviderInfo(
            provider="test",
            model_name="tool-bound",
            model_key=self.model_key,
        )

    def input_texts(self) -> tuple[str, ...]:
        return ("tool-bound input",)

    def input_policy_keys(self) -> tuple[str, ...]:
        return ()

    def capture_request(self, *, guidance: str | None) -> ModelRequest:
        return ModelRequest(
            parts=[TextPart(role="system", text=guidance or ""), TextPart(text="tool-bound input")]
        )

    async def invoke_model_response(self, *, guidance: str | None) -> ModelResponse:
        assert guidance is not None
        return ModelResponse(
            text="raw tool-bound provider response",
            usage=UsageStats(
                input_tokens=13,
                output_tokens=8,
                total_tokens=21,
                total_cost=0.000034,
            ),
            raw_provider=self.provider_info,
        )


class MisreportingToolBoundStubAdapter(ToolBoundStubAdapter):
    async def invoke_model_response(self, *, guidance: str | None) -> ModelResponse:
        response = await super().invoke_model_response(guidance=guidance)
        response.raw_provider = ProviderInfo(
            provider="response-metadata",
            model_name="untrusted-model",
            model_key="response-metadata/untrusted-model",
        )
        return response


@pytest.mark.asyncio
async def test_generate_normalizes_one_safe_record_without_prompt_or_response() -> None:
    observer = CapturingObserver()
    gateway = _gateway(observer)
    model = StubLLM()

    result = await gateway.generate(
        model,
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        context=ModelInvocationContext.graph_llm_node(
            prompt_ref="projects/demo/prompts.py::SYSTEM",
            prompt_version="a1b2c3d4",
        ),
    )

    assert model.calls == 1
    assert result.response.text == "raw provider response"
    assert result.telemetry.invocation_id == observer.started[0].invocation_id
    assert result.telemetry.attempt_id == observer.started[0].attempt_id
    assert result.telemetry.input_tokens == 11
    assert result.telemetry.output_tokens == 7
    assert result.telemetry.total_tokens == 18
    assert result.telemetry.cost_micros == 21
    assert result.telemetry.prompt_ref == "projects/demo/prompts.py::SYSTEM"
    assert result.telemetry.prompt_version == "a1b2c3d4"
    assert observer.succeeded == [result.telemetry]
    assert observer.failed == []
    assert "raw prompt" not in repr(result.telemetry)
    assert "raw provider response" not in repr(result.telemetry)
    assert result.telemetry.guidance_evidence is not None
    assert result.telemetry.guidance_evidence.outcome == "applied_once"
    assert model.requests[0].system is not None
    assert "Preserve the operator's declared intent" in model.requests[0].system


@pytest.mark.asyncio
async def test_forbidden_origin_preserves_request_and_emits_not_applicable() -> None:
    model = StubLLM()
    request = ModelRequest(system="extract exactly", parts=[TextPart(text="payload")])

    result = await _gateway().generate(
        model,
        request,
        context=ModelInvocationContext.ner_extraction(),
    )

    assert model.requests == [request]
    assert result.telemetry.guidance_evidence is not None
    assert result.telemetry.guidance_evidence.outcome == "not_applicable"
    assert result.telemetry.guidance_evidence.descriptor is None


@pytest.mark.asyncio
async def test_caller_injected_guidance_rejects_before_provider_io() -> None:
    model = StubLLM()
    release = default_agentic_guidance_release()
    request = ModelRequest(system=release.artifact_content, parts=[TextPart(text="payload")])

    with pytest.raises(ValueError, match="already contains"):
        await _gateway().generate(
            model,
            request,
            context=ModelInvocationContext.graph_llm_node(),
        )

    assert model.calls == 0

    part_model = StubLLM()
    with pytest.raises(ValueError, match="already contains"):
        await _gateway().generate(
            part_model,
            ModelRequest(parts=[TextPart(text=release.artifact_content)]),
            context=ModelInvocationContext.graph_llm_node(),
        )
    assert part_model.calls == 0

    for override_request in (
        ModelRequest(
            parts=[TextPart(text="payload")],
            metadata={"purpose": "structured_extraction"},
        ),
        ModelRequest(
            parts=[TextPart(text="payload")],
            provider_config={"guidance_mode": "forbidden"},
        ),
        ModelRequest(
            parts=[TextPart(text="payload")],
            metadata={"mode": "forbidden", "artifact_version": "v0"},
        ),
        ModelRequest(
            parts=[TextPart(text="payload")],
            provider_config={"content_digest": "0" * 64, "policy_digest": "0" * 64},
        ),
    ):
        override_model = StubLLM()
        with pytest.raises(ValueError, match="caller-owned guidance policy"):
            await _gateway().generate(
                override_model,
                override_request,
                context=ModelInvocationContext.graph_llm_node(),
            )
        assert override_model.calls == 0


@pytest.mark.asyncio
async def test_gateway_records_every_retry_as_a_distinct_provider_attempt() -> None:
    class FlakyLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            if self.calls == 0:
                self.calls += 1
                raise ConnectionError("raw provider failure")
            return await super()._generate(request)

    observer = CapturingObserver()
    model = FlakyLLM()
    result = await _gateway(observer).generate(
        model,
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        retry_policy=RetryPolicy(max_attempts=2, backoff="none", retry_on=["network"]),
        context=_DEFAULT_CONTEXT,
    )

    first_attempt, second_attempt = observer.started
    assert model.calls == 2
    assert result.telemetry.attempt_id == second_attempt.attempt_id
    assert first_attempt.invocation_id == second_attempt.invocation_id
    assert first_attempt.attempt_id != second_attempt.attempt_id
    assert observer.failed[0].attempt_id == first_attempt.attempt_id
    assert observer.succeeded == [result.telemetry]


@pytest.mark.asyncio
async def test_runtime_gateway_pins_selected_release_across_config_change() -> None:
    previous = get_core_config()
    try:
        set_core_config(
            RouterConfig(agentic_guidance=AgenticGuidanceSettings(release_id="2026.07.0"))
        )
        gateway = runtime_gateway.create_runtime_model_invocation_gateway()
        set_core_config(
            RouterConfig(agentic_guidance=AgenticGuidanceSettings(release_id="2026.07.1"))
        )

        result = await gateway.generate(
            StubLLM(),
            ModelRequest(parts=[TextPart(text="bounded")]),
            context=ModelInvocationContext.graph_llm_node(),
        )
    finally:
        set_core_config(previous)

    evidence = result.telemetry.guidance_evidence
    assert evidence is not None
    assert evidence.descriptor is not None
    assert evidence.descriptor.release_id == "2026.07.0"


@pytest.mark.asyncio
async def test_gateway_copies_only_trusted_registration_hash_to_safe_telemetry() -> None:
    observer = CapturingObserver()
    registration_hash = EvidenceHash("d" * 64)
    gateway = _gateway(observer, registration_hash=registration_hash)

    result = await gateway.generate(
        StubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        context=_DEFAULT_CONTEXT,
    )

    assert observer.started[0].registration_hash == registration_hash.value
    assert result.telemetry.registration_hash == registration_hash.value
    with pytest.raises(ValueError, match="extra_forbidden"):
        ModelInvocationContext.model_validate({"registration_hash": registration_hash.value})


@pytest.mark.asyncio
async def test_runtime_gateway_copies_the_active_trusted_registration_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = UUID("52000000-0000-4000-8000-000000000052")
    trace_id = UUID("62000000-0000-4000-8000-000000000062")
    registration_hash = EvidenceHash("e" * 64)
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=run_id,
        trace_id=trace_id,
        registration_hash=registration_hash,
    )
    recorder = RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )
    monkeypatch.setattr(runtime_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(runtime_gateway, "get_active_runtime_evidence_identity", lambda: identity)

    result = await runtime_gateway.create_runtime_model_invocation_gateway().generate(
        StubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        context=_DEFAULT_CONTEXT,
    )

    assert result.telemetry.registration_hash == registration_hash.value


@pytest.mark.asyncio
async def test_generate_rejects_malformed_usage_with_a_sanitized_failure_record() -> None:
    class MalformedUsageLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            self.calls += 1
            return ModelResponse(
                text="raw provider response",
                usage=UsageStats(input_tokens=-1, output_tokens=7),
                raw_provider=self.provider_info,
            )

    observer = CapturingObserver()
    gateway = _gateway(observer)

    with pytest.raises(ModelError):
        await gateway.generate(
            MalformedUsageLLM(),
            ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
            context=_DEFAULT_CONTEXT,
        )

    assert len(observer.failed) == 1
    failure = observer.failed[0]
    assert failure.status == "failed"
    assert failure.error_code == "ROUTER_MODEL_ERROR"
    assert "raw prompt" not in repr(failure)
    assert "raw provider response" not in repr(failure)


@pytest.mark.asyncio
async def test_fallback_generate_preserves_one_logical_id_and_child_attempt_lineage() -> None:
    class FailingLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            raise ModelQuotaExhaustedError("raw provider failure", provider_info=self.provider_info)

    fallback = FallbackModel(
        None,
        ["test/primary", "test/backup"],
        "fallback",
        RouterConfig(),
    )
    backup = StubLLM()
    fallback._candidates = [("test/primary", FailingLLM()), ("test/backup", backup)]
    observer = CapturingObserver()

    result = await _gateway(observer).generate(
        fallback,
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        context=_DEFAULT_CONTEXT,
    )

    logical_attempt, first_provider_attempt, second_provider_attempt = observer.started
    assert result.response.text == "raw provider response"
    assert result.telemetry.record_scope == "logical_invocation"
    assert result.telemetry.invocation_id == logical_attempt.invocation_id
    assert logical_attempt.parent_attempt_id is None
    assert logical_attempt.guidance_evidence is not None
    assert logical_attempt.guidance_evidence.outcome == "applied_once"
    assert first_provider_attempt.guidance_evidence is None
    assert second_provider_attempt.guidance_evidence is None
    assert backup.requests[0].system is not None
    assert backup.requests[0].system.count("Preserve the operator's declared intent") == 1
    assert first_provider_attempt.invocation_id == logical_attempt.invocation_id
    assert second_provider_attempt.invocation_id == logical_attempt.invocation_id
    assert first_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert second_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert observer.failed[0].record_scope == "provider_attempt"
    assert observer.failed[0].attempt_id == first_provider_attempt.attempt_id
    assert observer.succeeded[0].record_scope == "provider_attempt"
    assert observer.succeeded[0].attempt_id == second_provider_attempt.attempt_id
    assert observer.succeeded[1].record_scope == "logical_invocation"


@pytest.mark.asyncio
async def test_fallback_provider_retries_keep_child_attempt_lineage() -> None:
    class FlakyLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            if self.calls == 0:
                self.calls += 1
                raise ConnectionError("raw provider failure")
            return await super()._generate(request)

    primary = FlakyLLM()
    fallback = FallbackModel(
        None,
        ["test/primary"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [("test/primary", primary)]
    observer = CapturingObserver()

    result = await _gateway(observer).generate(
        fallback,
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        retry_policy=RetryPolicy(max_attempts=2, backoff="none", retry_on=["network"]),
        context=_DEFAULT_CONTEXT,
    )

    logical_attempt, first_provider_attempt, second_provider_attempt = observer.started
    assert primary.calls == 2
    assert result.telemetry.attempt_id == logical_attempt.attempt_id
    assert first_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert second_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert first_provider_attempt.invocation_id == second_provider_attempt.invocation_id
    assert first_provider_attempt.attempt_id != second_provider_attempt.attempt_id
    assert observer.failed[0].attempt_id == first_provider_attempt.attempt_id
    assert observer.succeeded[0].attempt_id == second_provider_attempt.attempt_id


@pytest.mark.asyncio
async def test_fallback_trace_totals_count_only_provider_attempt_usage() -> None:
    class FailingLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            raise ModelQuotaExhaustedError("raw provider failure", provider_info=self.provider_info)

    run_id = UUID("31000000-0000-4000-8000-000000000031")
    trace_id = UUID("32000000-0000-4000-8000-000000000032")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )
    fallback = FallbackModel(
        None,
        ["test/primary", "test/backup"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [("test/primary", FailingLLM()), ("test/backup", StubLLM())]

    await _gateway(RunRecorderModelInvocationObserver(recorder)).generate(
        fallback,
        ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
        context=_DEFAULT_CONTEXT,
    )

    snapshot = recorder.control_snapshot()
    terminal = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )
    assert snapshot.model_attempts == 3
    assert snapshot.failed_model_attempts == 1
    assert snapshot.input_tokens == 11
    assert snapshot.output_tokens == 7
    assert snapshot.cost_micros == 21
    assert terminal.steps[1].parent_attempt_id == terminal.steps[0].attempt_id
    assert terminal.steps[2].parent_attempt_id == terminal.steps[0].attempt_id
    assert "raw prompt" not in repr(terminal)


@pytest.mark.asyncio
async def test_fallback_stream_preserves_one_logical_id_and_child_attempt_lineage() -> None:
    class FailingStreamLLM(StubLLM):
        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            raise ModelQuotaExhaustedError("raw provider failure", provider_info=self.provider_info)
            yield FinalTextEvent(text="unreachable")

    fallback = FallbackModel(
        None,
        ["test/primary", "test/backup"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [
        ("test/primary", FailingStreamLLM()),
        ("test/backup", StreamingStubLLM()),
    ]
    observer = CapturingObserver()

    events = [
        event
        async for event in _gateway(observer).stream(
            fallback,
            ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
            context=_DEFAULT_CONTEXT,
        )
    ]

    logical_attempt, first_provider_attempt, second_provider_attempt = observer.started
    assert len(events) == 2
    assert logical_attempt.parent_attempt_id is None
    assert first_provider_attempt.invocation_id == logical_attempt.invocation_id
    assert second_provider_attempt.invocation_id == logical_attempt.invocation_id
    assert first_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert second_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert observer.failed[0].attempt_id == first_provider_attempt.attempt_id
    assert observer.succeeded[0].attempt_id == second_provider_attempt.attempt_id
    assert observer.succeeded[1].record_scope == "logical_invocation"


@pytest.mark.asyncio
async def test_fallback_stream_skips_an_initial_provider_error_event() -> None:
    class ErrorEventLLM(StubLLM):
        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            yield ErrorEvent(error="raw provider stream error")

    fallback = FallbackModel(
        None,
        ["test/primary", "test/backup"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [
        ("test/primary", ErrorEventLLM()),
        ("test/backup", StreamingStubLLM()),
    ]
    observer = CapturingObserver()

    events = [
        event
        async for event in _gateway(observer).stream(
            fallback,
            ModelRequest(parts=[TextPart(text="raw prompt must not enter telemetry")]),
            context=_DEFAULT_CONTEXT,
        )
    ]

    logical_attempt, failed_provider_attempt, succeeded_provider_attempt = observer.started
    assert not any(isinstance(event, ErrorEvent) for event in events)
    assert any(isinstance(event, TextDeltaEvent) for event in events)
    assert failed_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert succeeded_provider_attempt.parent_attempt_id == logical_attempt.attempt_id
    assert observer.failed[0].attempt_id == failed_provider_attempt.attempt_id


@pytest.mark.asyncio
async def test_runtime_fault_observer_records_one_udb_reference_for_a_failed_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            raise ConnectionError("raw provider failure")

    run_id = UUID("11000000-0000-4000-8000-000000000011")
    trace_id = UUID("12000000-0000-4000-8000-000000000012")
    occurrence_id = UUID("13000000-0000-4000-8000-000000000013")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )
    calls: list[UUID] = []

    async def _report_failure(
        *,
        identity: ExecutionIdentity,
        attempt_id: UUID,
        model_key: str,
        error_code: str,
        fault_class: FaultClass,
        secured_attempt_id: UUID | None = None,
    ) -> FaultRef:
        assert identity.trace_id == trace_id
        assert secured_attempt_id is None
        assert model_key == "test/gateway"
        assert error_code == "provider_error"
        assert fault_class == "infra_fault"
        calls.append(attempt_id)
        return FaultRef(occurrence_id)

    monkeypatch.setattr(
        runtime_gateway, "report_model_invocation_failure_evidence", _report_failure
    )
    observer = CompositeModelInvocationObserver(
        (
            RunRecorderModelInvocationObserver(recorder),
            RuntimeModelInvocationUdbObserver(
                identity=ExecutionIdentity(
                    tenant_id="tenant-1",
                    principal_id="user-1",
                    project_id="project-1",
                    graph_id="project:project-1:graph-1",
                    run_id=run_id,
                    trace_id=trace_id,
                ),
                recorder=recorder,
            ),
        )
    )

    with pytest.raises(ConnectionError):
        await _gateway(observer).generate(
            FailingLLM(),
            ModelRequest(parts=[TextPart(text="raw prompt must not enter UDB")]),
            context=_DEFAULT_CONTEXT,
        )

    snapshot = recorder.control_snapshot()
    assert len(calls) == 2
    assert snapshot.failed_model_attempts == 2
    assert [fault.ref_id for fault in snapshot.fault_refs] == [occurrence_id, occurrence_id]
    assert "raw prompt" not in repr(snapshot)


@pytest.mark.asyncio
async def test_cancelled_attempt_records_trace_cancellation_without_udb_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class CancelledLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            raise asyncio.CancelledError()

    run_id = UUID("14000000-0000-4000-8000-000000000014")
    trace_id = UUID("15000000-0000-4000-8000-000000000015")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    async def _unexpected_udb_delivery(
        *,
        identity: ExecutionIdentity,
        attempt_id: UUID,
        model_key: str,
        error_code: str,
        fault_class: FaultClass,
        secured_attempt_id: UUID | None = None,
    ) -> FaultRef:
        _ = identity, attempt_id, model_key, error_code, fault_class, secured_attempt_id
        raise AssertionError("cancelled model invocation must not reach UDB")

    monkeypatch.setattr(
        runtime_gateway,
        "report_model_invocation_failure_evidence",
        _unexpected_udb_delivery,
    )
    observer = CompositeModelInvocationObserver(
        (
            RunRecorderModelInvocationObserver(recorder),
            RuntimeModelInvocationUdbObserver(
                identity=ExecutionIdentity(
                    tenant_id="tenant-1",
                    principal_id="user-1",
                    project_id="project-1",
                    graph_id="project:project-1:graph-1",
                    run_id=run_id,
                    trace_id=trace_id,
                ),
                recorder=recorder,
            ),
        )
    )

    with pytest.raises(asyncio.CancelledError):
        await _gateway(observer).generate(
            CancelledLLM(),
            ModelRequest(parts=[TextPart(text="raw prompt must not enter UDB")]),
            context=_DEFAULT_CONTEXT,
        )

    snapshot = recorder.control_snapshot()
    assert snapshot.failed_model_attempts == 1
    assert snapshot.fault_refs == ()


@pytest.mark.asyncio
async def test_gateway_preserves_the_single_runtime_recorder_callback_projection() -> None:
    run_id = UUID("30000000-0000-4000-8000-000000000003")
    trace_id = UUID("40000000-0000-4000-8000-000000000004")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    response = await model_telemetry(
        StubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt must not enter control evidence")]),
        RunnableConfig(callbacks=[recorder]),
        invocation_context=ModelInvocationContext.graph_llm_node(),
        prompt_version="a1b2c3d4",
    )

    snapshot = recorder.control_snapshot()
    assert response.text == "raw provider response"
    assert snapshot.model_attempts == 1
    assert snapshot.input_tokens == 11
    assert snapshot.output_tokens == 7
    assert snapshot.cost_micros == 21
    assert "raw prompt" not in repr(snapshot)
    trace_steps = recorder.get_nested_steps()
    assert "raw prompt" not in repr(trace_steps)
    assert "raw provider response" not in repr(trace_steps)


@pytest.mark.asyncio
async def test_gateway_direct_recorder_adapter_uses_the_same_normalized_totals() -> None:
    run_id = UUID("50000000-0000-4000-8000-000000000005")
    trace_id = UUID("60000000-0000-4000-8000-000000000006")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    result = await _gateway(RunRecorderModelInvocationObserver(recorder)).generate(
        StubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt must not enter control evidence")]),
        context=_DEFAULT_CONTEXT,
    )

    snapshot = recorder.control_snapshot()
    assert snapshot.model_attempts == 1
    assert snapshot.input_tokens == result.telemetry.input_tokens == 11
    assert snapshot.output_tokens == result.telemetry.output_tokens == 7
    assert snapshot.cost_micros == result.telemetry.cost_micros == 21
    assert "raw prompt" not in repr(snapshot)
    terminal = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )
    assert terminal.steps[0].guidance_evidence == result.telemetry.guidance_evidence
    assert "Preserve the operator" not in repr(terminal.steps[0].guidance_evidence)


@pytest.mark.asyncio
async def test_required_recorder_start_failure_rejects_before_provider_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = UUID("52000000-0000-4000-8000-000000000052")
    trace_id = UUID("62000000-0000-4000-8000-000000000062")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    def reject_recording(*args: object, **kwargs: object) -> None:
        _ = args, kwargs
        raise ValueError("recorder full")

    monkeypatch.setattr(recorder, "record_model_start", reject_recording)
    model = StubLLM()

    with pytest.raises(ValueError, match="recorder full"):
        await _gateway(RunRecorderModelInvocationObserver(recorder)).generate(
            model,
            ModelRequest(parts=[TextPart(text="bounded")]),
            context=_DEFAULT_CONTEXT,
        )

    assert model.calls == 0


@pytest.mark.asyncio
async def test_callback_failure_does_not_replace_the_required_product_trace() -> None:
    class FailingCallbackObserver(ModelInvocationObserver):
        async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
            _ = attempt, request
            raise RuntimeError("optional callback unavailable")

        async def on_succeeded(
            self,
            record: SafeModelTelemetryRecord,
            response: ModelResponse,
        ) -> None:
            _ = record, response
            raise RuntimeError("optional callback unavailable")

        async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
            _ = record
            raise RuntimeError("optional callback unavailable")

    run_id = UUID("51000000-0000-4000-8000-000000000051")
    trace_id = UUID("61000000-0000-4000-8000-000000000061")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )
    gateway = _gateway(
        CompositeModelInvocationObserver(
            (RunRecorderModelInvocationObserver(recorder), FailingCallbackObserver())
        )
    )

    result = await gateway.generate(
        StubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt must not enter control evidence")]),
        context=_DEFAULT_CONTEXT,
    )

    snapshot = recorder.control_snapshot()
    assert result.response.text == "raw provider response"
    assert snapshot.model_attempts == 1
    assert snapshot.input_tokens == 11
    assert snapshot.output_tokens == 7
    assert snapshot.cost_micros == 21
    assert "raw prompt" not in repr(snapshot)


@pytest.mark.asyncio
async def test_stream_normalizes_usage_into_the_same_runtime_recorder() -> None:
    run_id = UUID("70000000-0000-4000-8000-000000000007")
    trace_id = UUID("80000000-0000-4000-8000-000000000008")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    events = [
        event
        async for event in _gateway(RunRecorderModelInvocationObserver(recorder)).stream(
            StreamingStubLLM(),
            ModelRequest(parts=[TextPart(text="raw prompt must not enter control evidence")]),
            context=_DEFAULT_CONTEXT,
        )
    ]

    snapshot = recorder.control_snapshot()
    assert len(events) == 2
    assert snapshot.model_attempts == 1
    assert snapshot.input_tokens == 3
    assert snapshot.output_tokens == 2
    assert snapshot.cost_micros == 9
    assert "raw prompt" not in repr(snapshot)


@pytest.mark.asyncio
async def test_stream_consumer_close_records_cancellation_without_provider_fault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = UUID("71000000-0000-4000-8000-000000000071")
    trace_id = UUID("81000000-0000-4000-8000-000000000081")
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=run_id,
        trace_id=trace_id,
    )
    recorder = RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    async def _unexpected_udb_delivery(
        *,
        identity: ExecutionIdentity,
        attempt_id: UUID,
        model_key: str,
        error_code: str,
        fault_class: FaultClass,
        secured_attempt_id: UUID | None = None,
    ) -> FaultRef:
        _ = identity, attempt_id, model_key, error_code, fault_class, secured_attempt_id
        raise AssertionError("closed model stream must not reach UDB")

    monkeypatch.setattr(
        runtime_gateway,
        "report_model_invocation_failure_evidence",
        _unexpected_udb_delivery,
    )
    capture = CapturingObserver()
    observer = CompositeModelInvocationObserver(
        (
            capture,
            RunRecorderModelInvocationObserver(recorder),
            RuntimeModelInvocationUdbObserver(identity=identity, recorder=recorder),
        )
    )
    iterator = _gateway(observer).stream(
        StreamingStubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt must not enter control evidence")]),
        context=_DEFAULT_CONTEXT,
    )

    first_event = await anext(iterator)
    assert isinstance(first_event, TextDeltaEvent)
    await iterator.aclose()

    assert capture.succeeded == []
    assert len(capture.failed) == 1
    assert capture.failed[0].status == "cancelled"
    assert capture.failed[0].error_code == "cancelled"
    assert capture.failed[0].fault_class is None
    assert capture.failed[0].guidance_evidence is not None
    assert capture.failed[0].guidance_evidence.outcome == "applied_once"
    snapshot = recorder.control_snapshot()
    assert snapshot.failed_model_attempts == 1
    assert snapshot.fault_refs == ()
    terminal = recorder.close(
        terminal_status="cancelled",
        terminal_reason=TerminalReason.CANCELLED,
    )
    assert terminal.steps[0].guidance_evidence == capture.failed[0].guidance_evidence


@pytest.mark.asyncio
async def test_fallback_stream_close_cancels_logical_and_child_attempts() -> None:
    fallback = FallbackModel(
        None,
        ["test/primary"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [("test/primary", StreamingStubLLM())]
    capture = CapturingObserver()
    iterator = _gateway(capture).stream(
        fallback,
        ModelRequest(parts=[TextPart(text="raw prompt must not enter control evidence")]),
        context=_DEFAULT_CONTEXT,
    )

    first_event = await anext(iterator)
    assert isinstance(first_event, TextDeltaEvent)
    await iterator.aclose()

    assert capture.succeeded == []
    assert len(capture.failed) == 2
    assert {record.record_scope for record in capture.failed} == {
        "logical_invocation",
        "provider_attempt",
    }
    assert all(record.status == "cancelled" for record in capture.failed)
    assert all(record.error_code == "cancelled" for record in capture.failed)
    assert all(record.fault_class is None for record in capture.failed)


@pytest.mark.asyncio
async def test_tool_bound_adapter_uses_the_same_safe_accounting_contract() -> None:
    run_id = UUID("90000000-0000-4000-8000-000000000009")
    trace_id = UUID("a0000000-0000-4000-8000-000000000010")
    recorder = RuntimeRunRecorder(
        ExecutionIdentity(
            tenant_id="tenant-1",
            principal_id="user-1",
            project_id="project-1",
            graph_id="project:project-1:graph-1",
            run_id=run_id,
            trace_id=trace_id,
        ),
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )

    result = await _gateway(RunRecorderModelInvocationObserver(recorder)).invoke_tool_bound(
        ToolBoundStubAdapter(), context=_DEFAULT_CONTEXT
    )

    snapshot = recorder.control_snapshot()
    assert result.telemetry.operation == "tool_bound"
    assert snapshot.model_attempts == 1
    assert snapshot.input_tokens == 13
    assert snapshot.output_tokens == 8
    assert snapshot.cost_micros == 34
    assert "raw tool-bound provider response" not in repr(result.telemetry)


def test_safe_telemetry_metadata_rejects_raw_content_labels() -> None:
    """CU-456 accepts only bounded identifier-shaped telemetry metadata."""
    with pytest.raises(ValidationError):
        ModelInvocationContext.graph_llm_node(prompt_ref="system prompt\nsecret")

    with pytest.raises(ValidationError):
        SafeModelTelemetryRecord(
            invocation_id=UUID("a1000000-0000-4000-8000-000000000001"),
            attempt_id=UUID("a2000000-0000-4000-8000-000000000002"),
            operation="generate",
            status="succeeded",
            model_key="test/gateway",
            provider="test",
            model_name="gateway",
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            cost_micros=0,
            error_code="provider error",
        )


@pytest.mark.asyncio
async def test_gateway_uses_selected_model_identity_not_response_metadata() -> None:
    """A provider response cannot supply identifiers to persisted telemetry."""

    class MisreportingStubLLM(StubLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            response = await super()._generate(request)
            response.raw_provider = ProviderInfo(
                provider="response-metadata",
                model_name="untrusted-model",
                model_key="response-metadata/untrusted-model",
            )
            return response

    result = await _gateway().generate(
        MisreportingStubLLM(),
        ModelRequest(parts=[TextPart(text="raw prompt stays outside telemetry")]),
        context=_DEFAULT_CONTEXT,
    )

    assert result.response.raw_provider.provider == "response-metadata"
    assert result.telemetry.provider == "test"
    assert result.telemetry.model_name == "gateway"
    assert result.telemetry.model_key == "test/gateway"


@pytest.mark.asyncio
async def test_tool_bound_gateway_uses_adapter_identity_not_response_metadata() -> None:
    """Tool-bound success telemetry also ignores provider response identity."""
    result = await _gateway().invoke_tool_bound(
        MisreportingToolBoundStubAdapter(), context=_DEFAULT_CONTEXT
    )

    assert result.response.raw_provider.provider == "response-metadata"
    assert result.telemetry.provider == "test"
    assert result.telemetry.model_name == "tool-bound"
    assert result.telemetry.model_key == "test/tool-bound"

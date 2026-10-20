"""Tests for the shared native classifier contract and gateway routing."""

from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator
from typing import ClassVar, Protocol, runtime_checkable
from uuid import uuid4

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from pydantic import ValidationError

from contextunity.router.core.config import RouterConfig, VerdictSettings
from contextunity.router.core.config.providers import OpenAIConfig, TypeSafeConfig
from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseClassifier, BaseLLM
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
from contextunity.router.modules.models.types import (
    ClassifierResponse,
    ErrorEvent,
    FinalTextEvent,
    ModelBudgetExceededError,
    ModelCapability,
    ModelCapabilityError,
    ModelError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ModelTimeoutError,
    ModelType,
    ProviderInfo,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.service.mixins.execution import runtime_evidence_setup
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
    reset_runtime_evidence,
    setup_runtime_evidence,
)

pytestmark = pytest.mark.unit


@runtime_checkable
class _ClosableModelEventStream(AsyncIterator[ModelStreamEvent], Protocol):
    """Model event iterator that exposes consumer-side closure."""

    async def aclose(self) -> None:
        """Close the stream and run its terminal cleanup."""
        ...


def _request(**overrides: object) -> ClassificationRequest:
    values: dict[str, object] = {
        "subject": "supplier offer",
        "options": [
            {"option_id": "sku-1", "description": "Trail stove, red"},
            {"option_id": "sku-2", "description": "Trail stove, coyote"},
        ],
    }
    values.update(overrides)
    return ClassificationRequest.model_validate(values)


def test_classifier_response_rejects_result_and_usage_assignment() -> None:
    response = ClassifierResponse(
        result=ClassificationResult(
            status="selected",
            selected_option_id="sku-1",
            reason_code="selected",
            confidence=0.9,
            margin=0.7,
        ),
        usage=UsageStats(input_tokens=10, output_tokens=2),
    )

    with pytest.raises(ValidationError):
        response.result = ClassificationResult(
            status="uncertain",
            selected_option_id=None,
            reason_code="uncertain",
            confidence=0.4,
            margin=0.0,
        )
    with pytest.raises(ValidationError):
        response.usage = UsageStats(input_tokens=20, output_tokens=4)


class StubClassifier(BaseClassifier):
    """Return a fixed result or a provider error for gateway tests."""

    def __init__(self, result: ClassificationResult | None = None, *, fail: bool = False) -> None:
        super().__init__(provider="test", model_name="classifier")
        self.result = result
        self.fail = fail
        self.calls = 0

    async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
        self.calls += 1
        if self.fail:
            raise ModelTimeoutError("provider timed out", provider_info=self.provider_info)
        assert request.options
        return self.result or ClassificationResult(
            status="selected",
            selected_option_id=request.options[0].option_id,
            reason_code="selected",
            confidence=0.91,
            margin=0.72,
        )


class StubLLM(BaseLLM):
    """Return one structured classification payload from the fallback path."""

    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset(
        {ModelCapability.TEXT_GENERATION, ModelCapability.STRUCTURED_OUTPUT}
    )

    def __init__(self) -> None:
        super().__init__(provider="test", model_name="structured")
        self.requests: list[ModelRequest] = []

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            text=(
                '{"status":"selected","selected_option_id":"sku-2",'
                '"reason_code":"selected","confidence":0.88,"margin":0.76}'
            ),
            raw_provider=self.provider_info,
        )

    def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request

        async def events() -> AsyncIterator[ModelStreamEvent]:
            yield FinalTextEvent(text="unused")

        return events()


class RecordingInvocationObserver:
    """Capture bounded gateway attempt lifecycle callbacks for tests."""

    def __init__(self) -> None:
        self.started: list[InvocationAttempt] = []
        self.succeeded: list[SafeModelTelemetryRecord] = []
        self.failed: list[SafeModelTelemetryRecord] = []

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        _ = request
        self.started.append(attempt)

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        _ = response
        self.succeeded.append(record)

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        self.failed.append(record)


def _gateway(observer: ModelInvocationObserver | None = None) -> ModelInvocationGateway:
    return ModelInvocationGateway(
        AgenticGuidancePolicy(default_agentic_guidance_release()),
        observer,
    )


class BudgetReservationStreamLLM(BaseLLM):
    """Exercise stream terminal paths through the active graph budget gate."""

    def __init__(self, first_mode: str) -> None:
        super().__init__(provider="openai", model_name="gpt-6-luna")
        self.first_mode = first_mode
        self.calls = 0
        self.provider_started = asyncio.Event()

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        _ = request
        return ModelResponse(text="unused", raw_provider=self.provider_info)

    def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request

        async def events() -> AsyncIterator[ModelStreamEvent]:
            self.calls += 1
            if self.calls == 1:
                if self.first_mode == "provider_error":
                    raise ModelError("provider unavailable", provider_info=self.provider_info)
                if self.first_mode == "error_event":
                    yield ErrorEvent(error="provider unavailable", provider_info=self.provider_info)
                    return
                if self.first_mode == "cancel":
                    self.provider_started.set()
                    await asyncio.Event().wait()
                if self.first_mode == "early_close":
                    self.provider_started.set()
                    yield TextDeltaEvent(delta="stream started")
                    await asyncio.Event().wait()
            yield FinalTextEvent(text="stream completed")
            yield UsageEvent(
                usage=UsageStats(
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    total_cost=0.0,
                )
            )

        return events()


class BudgetReservationToolBoundAdapter(ToolBoundModelAdapter):
    """Exercise tool-bound budget reservations with selectable provider outcomes."""

    def __init__(self, first_mode: str) -> None:
        self.first_mode = first_mode
        self.calls = 0
        self.provider_started = asyncio.Event()

    @property
    def model_key(self) -> str:
        return "openai/gpt-6-luna"

    @property
    def provider_info(self) -> ProviderInfo:
        return ProviderInfo(
            provider="openai",
            model_name="gpt-6-luna",
            model_key=self.model_key,
        )

    def input_texts(self) -> tuple[str, ...]:
        return ("tool-bound budget input",)

    def input_policy_keys(self) -> tuple[str, ...]:
        return ()

    def capture_request(self, *, guidance: str | None) -> ModelRequest:
        return ModelRequest(
            parts=[
                TextPart(role="system", text=guidance or ""),
                TextPart(text="tool-bound budget input"),
            ],
            max_output_tokens=1,
        )

    async def invoke_model_response(self, *, guidance: str | None) -> ModelResponse:
        assert guidance is not None
        self.calls += 1
        if self.calls == 1 and self.first_mode == "provider_error":
            raise ModelError("provider unavailable", provider_info=self.provider_info)
        if self.calls == 1 and self.first_mode == "cancel":
            self.provider_started.set()
            await asyncio.Event().wait()
        return ModelResponse(
            text="tool-bound response",
            usage=UsageStats(
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                total_cost=0.0,
            ),
            raw_provider=self.provider_info,
        )


class FailOnceRequiredInvocationObserver(ModelInvocationObserver):
    """Fail one success callback while advertising fail-closed delivery."""

    def __init__(self) -> None:
        self.fail_next_success = True

    @property
    def fail_closed(self) -> bool:
        return True

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        _ = attempt, request

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        _ = record, response
        if self.fail_next_success:
            self.fail_next_success = False
            raise RuntimeError("required success observer unavailable")

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        _ = record


def _reservation_cost_micros(request: ModelRequest, model_key: str) -> int:
    """Return the exact minimum cost preflight reserves for a bounded text request."""
    input_text = request.to_text_prompt(include_system=True)
    estimated_usage = UsageStats(
        input_tokens=max(1, len(input_text.encode("utf-8")) + 32),
        output_tokens=request.max_output_tokens or 1,
    ).estimate_cost(model_key)
    assert estimated_usage.total_cost is not None
    return max(1, math.ceil(estimated_usage.total_cost * 1_000_000))


def _setup_active_censor(
    monkeypatch: pytest.MonkeyPatch,
    *,
    max_cost_micros: int,
) -> runtime_evidence_setup.RuntimeEvidenceSetup:
    """Activate the production RouterCensor and RunRecorder for one test run."""
    config = RouterConfig(
        runtime_evidence_v1=True,
        task_dag_lifecycle_v1=True,
        verdict=VerdictSettings(mid_exec_enabled=True, max_cost_micros=max_cost_micros),
        openai=OpenAIConfig(api_key="test-openai-key"),
        typesafe=TypeSafeConfig(api_key="test-system-one-key"),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    token = ContextToken(
        token_id="token-1",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
    )
    project_config: RegisteredProjectConfig = {
        "project_id": "project-1",
        "registration_hash": "c" * 64,
        "graph": {
            "graph-1": {
                "config": {"verdict": {"verifier_ref": "node:deterministic_verifier"}},
                "nodes": [{"name": "deterministic_verifier", "type": "function"}],
            }
        },
    }
    tracer = BrainAutoTracer()
    return setup_runtime_evidence(
        token=token,
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=uuid4(),
        project_config=project_config,
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )


@pytest.mark.anyio
async def test_base_classifier_is_native_and_validates_the_closed_option_space() -> None:
    request = _request()
    classifier = StubClassifier(
        ClassificationResult(
            status="selected",
            selected_option_id="invented-sku",
            reason_code="selected",
            confidence=0.8,
            margin=0.4,
        )
    )

    result = await classifier.classify(request)

    assert classifier.model_type is ModelType.CLASSIFIER
    assert ModelCapability.CLASSIFICATION in classifier.model_capabilities
    assert result.model_dump(mode="json") == {
        "status": "uncertain",
        "selected_option_id": None,
        "reason_code": "invalid_candidate_id",
        "confidence": 0.8,
        "margin": 0.4,
    }


@pytest.mark.anyio
async def test_base_classifier_applies_threshold_and_short_circuits_empty_options() -> None:
    classifier = StubClassifier()
    uncertain = await classifier.classify(_request(threshold=0.95))
    no_match = await classifier.classify(_request(options=[]))

    assert uncertain.status == "uncertain"
    assert uncertain.reason_code == "uncertain"
    assert no_match.status == "no_match"
    assert classifier.calls == 1


@pytest.mark.anyio
async def test_gateway_prefers_native_classification_then_uses_structured_fallback() -> None:
    request = _request()
    native = StubClassifier(fail=True)
    llm = StubLLM()
    gateway = _gateway()

    result = await gateway.classify(
        request,
        [llm, native],
        context=ModelInvocationContext.platform_classify(),
        retry_policy=RetryPolicy(max_attempts=1),
    )

    assert native.calls == 1
    assert len(llm.requests) == 1
    assert llm.requests[0].response_format == "json_object"
    assert result.status == "selected"
    assert result.selected_option_id == "sku-2"


@pytest.mark.anyio
async def test_gateway_requires_caller_context_before_structured_fallback() -> None:
    observer = RecordingInvocationObserver()
    llm = StubLLM()

    with pytest.raises(ModelCapabilityError, match="caller-provided invocation context"):
        await _gateway(observer).classify(
            _request(),
            [llm],
            retry_policy=RetryPolicy(max_attempts=1),
        )

    assert llm.requests == []
    assert observer.started == []


@pytest.mark.anyio
async def test_gateway_skips_jev_llm_as_structured_classification_fallback() -> None:
    from contextunity.router.modules.models.llm.jevai import JevAILLM
    from contextunity.router.modules.models.registry import model_registry

    observer = RecordingInvocationObserver()
    jev = model_registry.create_llm(
        "typesafe/jev-1.13.0",
        config=RouterConfig(typesafe=TypeSafeConfig()),
    )
    assert isinstance(jev, JevAILLM)
    fallback = StubLLM()

    result = await _gateway(observer).classify(
        _request(),
        [jev, fallback],
        context=ModelInvocationContext.platform_classify(),
        retry_policy=RetryPolicy(max_attempts=1),
    )

    assert result.status == "selected"
    assert result.selected_option_id == "sku-2"
    assert len(observer.started) == 1
    assert observer.succeeded[0].provider == "test"
    assert observer.succeeded[0].model_name == "structured"
    assert observer.failed == []
    assert len(fallback.requests) == 1


@pytest.mark.anyio
async def test_gateway_rejects_jev_llm_without_structured_output_before_provider_io() -> None:
    from contextunity.router.modules.models.llm.jevai import JevAILLM
    from contextunity.router.modules.models.registry import model_registry

    jev = model_registry.get_llm(
        "typesafe/jev-1.13.0",
        config=RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
    )
    assert isinstance(jev, JevAILLM)

    observer = RecordingInvocationObserver()
    with pytest.raises(ModelCapabilityError, match="No candidate model supports classification"):
        await _gateway(observer).classify(
            _request(),
            [jev],
            context=ModelInvocationContext.platform_classify(),
            retry_policy=RetryPolicy(max_attempts=1),
        )

    assert ModelCapability.STRUCTURED_OUTPUT not in jev.model_capabilities
    assert observer.started == []
    assert observer.failed == []


@pytest.mark.anyio
async def test_gateway_uses_native_structured_output_candidate() -> None:
    observer = RecordingInvocationObserver()
    model = StubLLM()

    result = await _gateway(observer).classify(
        _request(),
        [model],
        context=ModelInvocationContext.platform_classify(),
        retry_policy=RetryPolicy(max_attempts=1),
    )

    assert result.status == "selected"
    assert result.selected_option_id == "sku-2"
    assert model.model_type is ModelType.LLM
    assert ModelCapability.STRUCTURED_OUTPUT in model.model_capabilities
    assert model.requests[0].response_format == "json_object"
    assert len(observer.started) == 1
    assert observer.succeeded[0].provider == "test"
    assert observer.succeeded[0].model_name == "structured"
    assert observer.failed == []


@pytest.mark.anyio
async def test_gateway_records_successful_native_classifier_attempt() -> None:
    observer = RecordingInvocationObserver()
    result = await _gateway(observer).classify(
        _request(),
        [StubClassifier()],
        retry_policy=RetryPolicy(max_attempts=1),
    )

    assert result.status == "selected"
    assert [attempt.operation for attempt in observer.started] == ["classify"]
    assert [record.operation for record in observer.succeeded] == ["classify"]
    assert observer.succeeded[0].status == "succeeded"
    assert observer.failed == []


@pytest.mark.parametrize(
    "first_mode",
    ["success", "error_event", "provider_error", "cancel", "early_close"],
)
@pytest.mark.anyio
async def test_stream_keeps_unknown_provider_spend_and_releases_successful_reservation(
    monkeypatch: pytest.MonkeyPatch,
    first_mode: str,
) -> None:
    context = ModelInvocationContext.platform_generation()
    request = ModelRequest(
        parts=[TextPart(text="stream budget reuse")],
        max_output_tokens=1,
    )
    policy = AgenticGuidancePolicy(default_agentic_guidance_release())
    guidance_evidence = policy.resolve(context.origin)
    guided_system = policy.apply(
        system=request.system,
        input_texts=tuple(part.text for part in request.parts if isinstance(part, TextPart)),
        evidence=guidance_evidence,
    )
    guided_request = request.model_copy(update={"system": guided_system}, deep=True)
    cost_limit = _reservation_cost_micros(guided_request, "openai/gpt-6-luna")
    setup = _setup_active_censor(monkeypatch, max_cost_micros=cost_limit)
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        gateway = ModelInvocationGateway(policy, RunRecorderModelInvocationObserver(recorder))
        model = BudgetReservationStreamLLM(first_mode)

        async def consume_stream() -> list[ModelStreamEvent]:
            return [event async for event in gateway.stream(model, request, context=context)]

        if first_mode == "provider_error":
            with pytest.raises(ModelError):
                await consume_stream()
        elif first_mode == "cancel":
            cancelled_call = asyncio.create_task(consume_stream())
            await asyncio.wait_for(model.provider_started.wait(), timeout=1)
            cancelled_call.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled_call
        elif first_mode == "early_close":
            stream = gateway.stream(model, request, context=context)
            assert isinstance(stream, _ClosableModelEventStream)
            first_event = await anext(stream)
            assert isinstance(first_event, TextDeltaEvent)
            await stream.aclose()
        else:
            first_events = await consume_stream()
            if first_mode == "error_event":
                assert len(first_events) == 1
                assert isinstance(first_events[0], ErrorEvent)

        if first_mode == "success":
            second_events = await consume_stream()
            assert model.calls == 2
            assert any(isinstance(event, FinalTextEvent) for event in second_events)
        else:
            with pytest.raises(ModelBudgetExceededError):
                await consume_stream()
            assert model.calls == 1
        snapshot = recorder.control_snapshot()
        assert snapshot.model_attempts == 2
    finally:
        reset_runtime_evidence(setup)


@pytest.mark.parametrize(
    "first_mode",
    ["success", "provider_error", "cancel", "success_observer_error"],
)
@pytest.mark.anyio
async def test_tool_bound_keeps_unknown_provider_spend_and_releases_successful_reservation(
    monkeypatch: pytest.MonkeyPatch,
    first_mode: str,
) -> None:
    context = ModelInvocationContext.platform_generation()
    adapter = BudgetReservationToolBoundAdapter(first_mode)
    policy = AgenticGuidancePolicy(default_agentic_guidance_release())
    evidence = policy.resolve(context.origin)
    guidance = policy.apply(
        system=None,
        input_texts=adapter.input_texts(),
        evidence=evidence,
    )
    captured_request = adapter.capture_request(guidance=guidance)
    cost_limit = _reservation_cost_micros(captured_request, adapter.model_key)
    setup = _setup_active_censor(monkeypatch, max_cost_micros=cost_limit)
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        observer: ModelInvocationObserver = RunRecorderModelInvocationObserver(recorder)
        if first_mode == "success_observer_error":
            observer = CompositeModelInvocationObserver(
                (observer, FailOnceRequiredInvocationObserver())
            )
        gateway = ModelInvocationGateway(policy, observer)

        if first_mode == "provider_error":
            with pytest.raises(ModelError):
                await gateway.invoke_tool_bound(adapter, context=context)
        elif first_mode == "cancel":
            cancelled_call = asyncio.create_task(
                gateway.invoke_tool_bound(adapter, context=context)
            )
            await asyncio.wait_for(adapter.provider_started.wait(), timeout=1)
            cancelled_call.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled_call
        elif first_mode == "success_observer_error":
            with pytest.raises(RuntimeError, match="required success observer unavailable"):
                await gateway.invoke_tool_bound(adapter, context=context)
        else:
            await gateway.invoke_tool_bound(adapter, context=context)

        if first_mode in {"provider_error", "cancel"}:
            with pytest.raises(ModelBudgetExceededError):
                await gateway.invoke_tool_bound(adapter, context=context)
            assert adapter.calls == 1
        else:
            result = await gateway.invoke_tool_bound(adapter, context=context)
            assert result.response.text == "tool-bound response"
            assert adapter.calls == 2
        snapshot = recorder.control_snapshot()
        assert snapshot.model_attempts == 2
    finally:
        reset_runtime_evidence(setup)

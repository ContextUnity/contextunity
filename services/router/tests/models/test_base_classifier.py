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
from contextunity.router.modules.models.classifier.fallback import StructuredOutputLLMClassifier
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
    ModelExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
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
    get_active_router_censor,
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
            raise ModelError("provider unavailable", provider_info=self.provider_info)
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


class ReplacedUnderlyingStructuredClassifier(StructuredOutputLLMClassifier):
    """Expose a stale wrapper capability state for gateway-filter tests."""

    def replace_underlying_model(self, model: BaseLLM) -> None:
        """Replace the wrapped model after construction to exercise defensive filtering."""
        self._model = model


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
    jev = model_registry.get_llm(
        "typesafe/jev-1.13.0",
        config=RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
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


def test_structured_output_classifier_rejects_jev_at_construction() -> None:
    from contextunity.router.modules.models.llm.jevai import JevAILLM
    from contextunity.router.modules.models.registry import model_registry

    jev = model_registry.get_llm(
        "typesafe/jev-1.13.0",
        config=RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
    )
    assert isinstance(jev, JevAILLM)

    with pytest.raises(ModelCapabilityError, match="does not declare structured-output"):
        StructuredOutputLLMClassifier(jev)


@pytest.mark.anyio
async def test_gateway_rejects_incompatible_structured_wrapper_and_uses_declared_wrapper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.llm.jevai import JevAILLM
    from contextunity.router.modules.models.registry import model_registry

    observer = RecordingInvocationObserver()
    jev = model_registry.get_llm(
        "typesafe/jev-1.13.0",
        config=RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
    )
    assert isinstance(jev, JevAILLM)
    incompatible = ReplacedUnderlyingStructuredClassifier(StubLLM())
    incompatible.replace_underlying_model(jev)
    compatible_model = StubLLM()
    compatible = StructuredOutputLLMClassifier(compatible_model)
    jev_requests: list[ModelRequest] = []

    async def jev_generate(request: ModelRequest) -> ModelResponse:
        jev_requests.append(request)
        return ModelResponse(
            text=ClassificationResult(
                status="selected",
                selected_option_id="sku-1",
                reason_code="selected",
            ).model_dump_json(),
            raw_provider=jev.provider_info,
        )

    monkeypatch.setattr(jev, "_generate", jev_generate)

    result = await _gateway(observer).classify(
        _request(),
        [incompatible, compatible],
        context=ModelInvocationContext.platform_classify(),
        retry_policy=RetryPolicy(max_attempts=1),
    )

    assert result.status == "selected"
    assert result.selected_option_id == "sku-2"
    assert jev_requests == []
    assert len(observer.started) == 1
    assert ModelCapability.STRUCTURED_OUTPUT in incompatible.model_capabilities
    assert ModelCapability.STRUCTURED_OUTPUT not in incompatible.model.model_capabilities
    assert compatible.model_capabilities == frozenset(
        {ModelCapability.CLASSIFICATION, ModelCapability.STRUCTURED_OUTPUT}
    )
    assert observer.succeeded[0].provider == "test"
    assert observer.succeeded[0].model_name == "structured"
    assert observer.failed == []
    assert compatible_model.requests[0].response_format == "json_object"


@pytest.mark.anyio
async def test_structured_output_adapter_fails_closed_outside_gateway() -> None:
    model = StubLLM()
    classifier = StructuredOutputLLMClassifier(model)

    with pytest.raises(
        ModelCapabilityError, match="must be invoked through ModelInvocationGateway"
    ):
        await classifier.classify(_request(), retry_policy=RetryPolicy(max_attempts=1))

    assert model.requests == []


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


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["openai_decisions", "typesafe_alias"])
async def test_active_censor_preflight_accepts_configured_native_model_defaults(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier
    from contextunity.router.modules.models.classifier.openai import OpenAIDecisionClassifier

    setup = _setup_active_censor(monkeypatch, max_cost_micros=1_000_000)
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        if provider == "openai_decisions":
            classifier: BaseClassifier = OpenAIDecisionClassifier(
                RouterConfig(openai=OpenAIConfig(api_key="test-openai-key"))
            )
            response_body = (
                b'{"model":"gpt-6-luna","answers":[{"type":"choice",'
                b'"name":"classification","choice":"sku-2","probabilities":'
                b'[{"value":"sku-1","probability":0.1},'
                b'{"value":"sku-2","probability":0.88},'
                b'{"value":"__no_match__","probability":0.02}],"confidence":0.84}],'
                b'"usage":{"input_tokens":50,"output_tokens":2}}'
            )
        else:
            classifier = JevClassifier(
                RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
                model_name="jev-latest",
            )
            response_body = (
                b'{"model":"jev-1.13.0","answers":{"classification":'
                b'{"type":"choice","choice":"sku-2","probabilities":'
                b'{"sku-1":0.1,"sku-2":0.88,"__no_match__":0.02},"confidence":0.84}},'
                b'"usage":{"input_tokens":50,"output_tokens":2}}'
            )

        provider_calls = 0

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            return response_body

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        result = await gateway.classify(
            _request(),
            [classifier],
            retry_policy=RetryPolicy(max_attempts=1),
        )

        assert result.status == "selected"
        assert provider_calls == 1
        snapshot = recorder.control_snapshot()
        assert snapshot.model_attempts == 1
        assert snapshot.input_tokens == 50
        assert snapshot.output_tokens == 2
        assert snapshot.cost_micros == (5 if provider == "openai_decisions" else 2)
    finally:
        reset_runtime_evidence(setup)


@pytest.mark.anyio
async def test_successful_native_usage_debits_active_budget_and_gates_the_next_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    request = _request()
    budget_input_tokens = max(1, len(request.model_dump_json().encode("utf-8")) + 32)
    max_cost_micros = math.ceil(budget_input_tokens * 0.042)
    setup = _setup_active_censor(monkeypatch, max_cost_micros=max_cost_micros)
    try:
        recorder = get_active_run_recorder()
        censor = get_active_router_censor()
        assert recorder is not None
        assert censor is not None
        assert censor.policy.max_cost_micros == max_cost_micros
        classifier = JevClassifier(
            RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
            model_name="jev-1.13.0",
        )
        fallback_model = StubLLM()
        provider_calls = 0

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            return (
                '{"model":"jev-1.13.0","answers":{"classification":'
                '{"type":"choice","choice":"sku-2","probabilities":'
                '{"sku-1":0.1,"sku-2":0.88,"__no_match__":0.02},"confidence":0.84}},'
                f'"usage":{{"input_tokens":{budget_input_tokens},"output_tokens":1000}}}}'
            ).encode("utf-8")

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )
        before = recorder.control_snapshot()

        result = await gateway.classify(
            request,
            [classifier],
            retry_policy=RetryPolicy(max_attempts=1),
        )

        after_success = recorder.control_snapshot()
        assert result.status == "selected"
        assert after_success.model_attempts == before.model_attempts + 1
        assert after_success.input_tokens == before.input_tokens + budget_input_tokens
        assert after_success.output_tokens == before.output_tokens + 1000
        assert after_success.cost_micros > before.cost_micros

        with pytest.raises(ModelBudgetExceededError):
            await gateway.classify(
                request,
                [classifier, fallback_model],
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
            )

        assert provider_calls == 1
        assert fallback_model.requests == []
        after_denial = recorder.control_snapshot()
        assert after_denial.model_attempts == after_success.model_attempts + 1
        assert after_denial.failed_model_attempts == after_success.failed_model_attempts + 1
        assert after_denial.input_tokens == after_success.input_tokens
        assert after_denial.output_tokens == after_success.output_tokens
        assert after_denial.cost_micros == after_success.cost_micros
    finally:
        reset_runtime_evidence(setup)


@pytest.mark.anyio
async def test_gateway_atomically_reserves_budget_before_concurrent_classifier_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    request = _request()
    estimated_input_tokens = max(1, len(request.model_dump_json().encode("utf-8")) + 32)
    cost_limit_micros = math.ceil(estimated_input_tokens * 0.042)
    setup = _setup_active_censor(monkeypatch, max_cost_micros=cost_limit_micros)
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        classifier = JevClassifier(
            RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
            model_name="jev-1.13.0",
        )
        provider_calls = 0
        provider_started = asyncio.Event()
        release_provider = asyncio.Event()

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            provider_started.set()
            await release_provider.wait()
            return (
                '{"model":"jev-1.13.0","answers":{"classification":'
                '{"type":"choice","choice":"sku-2","probabilities":'
                '{"sku-1":0.1,"sku-2":0.88,"__no_match__":0.02},"confidence":0.84}},'
                f'"usage":{{"input_tokens":{estimated_input_tokens},"output_tokens":0}}}}'
            ).encode("utf-8")

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        async def invoke() -> ClassificationResult:
            return await gateway.classify(
                request,
                [classifier],
                retry_policy=RetryPolicy(max_attempts=1),
            )

        calls = [asyncio.create_task(invoke()), asyncio.create_task(invoke())]
        await asyncio.wait_for(provider_started.wait(), timeout=1)
        await asyncio.sleep(0.01)
        release_provider.set()
        outcomes = await asyncio.gather(*calls, return_exceptions=True)

        assert provider_calls == 1
        assert sum(isinstance(outcome, ClassificationResult) for outcome in outcomes) == 1
        assert sum(isinstance(outcome, ModelBudgetExceededError) for outcome in outcomes) == 1
        snapshot = recorder.control_snapshot()
        assert snapshot.model_attempts == 2
        assert snapshot.failed_model_attempts == 1
    finally:
        reset_runtime_evidence(setup)


@pytest.mark.anyio
async def test_gateway_retains_classifier_budget_after_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    request = _request()
    estimated_input_tokens = max(1, len(request.model_dump_json().encode("utf-8")) + 32)
    setup = _setup_active_censor(
        monkeypatch,
        max_cost_micros=math.ceil(estimated_input_tokens * 0.042),
    )
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        classifier = JevClassifier(
            RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
            model_name="jev-1.13.0",
        )
        provider_calls = 0

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            if provider_calls == 1:
                raise ModelError("provider unavailable", provider_info=classifier.provider_info)
            return (
                '{"model":"jev-1.13.0","answers":{"classification":'
                '{"type":"choice","choice":"sku-2","probabilities":'
                '{"sku-1":0.1,"sku-2":0.88,"__no_match__":0.02},"confidence":0.84}},'
                f'"usage":{{"input_tokens":{estimated_input_tokens},"output_tokens":0}}}}'
            ).encode("utf-8")

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        async def invoke() -> ClassificationResult:
            return await gateway.classify(
                request,
                [classifier],
                retry_policy=RetryPolicy(max_attempts=1),
            )

        with pytest.raises(ModelExhaustedError) as raised:
            await invoke()
        assert isinstance(raised.value.__cause__, ModelError)
        assert "provider unavailable" in str(raised.value.__cause__)
        with pytest.raises(ModelBudgetExceededError):
            await invoke()

        snapshot = recorder.control_snapshot()
        assert provider_calls == 1
        assert snapshot.model_attempts == 2
        assert snapshot.failed_model_attempts == 2
    finally:
        reset_runtime_evidence(setup)


@pytest.mark.anyio
async def test_gateway_retains_classifier_budget_after_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    request = _request()
    estimated_input_tokens = max(1, len(request.model_dump_json().encode("utf-8")) + 32)
    setup = _setup_active_censor(
        monkeypatch,
        max_cost_micros=math.ceil(estimated_input_tokens * 0.042),
    )
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        classifier = JevClassifier(
            RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
            model_name="jev-1.13.0",
        )
        provider_calls = 0
        provider_started = asyncio.Event()
        wait_for_cancellation = asyncio.Event()

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            if provider_calls == 1:
                provider_started.set()
                await wait_for_cancellation.wait()
            return (
                '{"model":"jev-1.13.0","answers":{"classification":'
                '{"type":"choice","choice":"sku-2","probabilities":'
                '{"sku-1":0.1,"sku-2":0.88,"__no_match__":0.02},"confidence":0.84}},'
                f'"usage":{{"input_tokens":{estimated_input_tokens},"output_tokens":0}}}}'
            ).encode("utf-8")

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        async def invoke() -> ClassificationResult:
            return await gateway.classify(
                request,
                [classifier],
                retry_policy=RetryPolicy(max_attempts=1),
            )

        cancelled_call = asyncio.create_task(invoke())
        await asyncio.wait_for(provider_started.wait(), timeout=1)
        cancelled_call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled_call
        with pytest.raises(ModelBudgetExceededError):
            await invoke()

        snapshot = recorder.control_snapshot()
        assert provider_calls == 1
        assert snapshot.model_attempts == 2
        assert snapshot.failed_model_attempts == 2
    finally:
        reset_runtime_evidence(setup)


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


@pytest.mark.anyio
async def test_decisions_without_provider_usage_fails_closed_at_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.openai import OpenAIDecisionClassifier

    request = _request()
    setup = _setup_active_censor(monkeypatch, max_cost_micros=1_000_000)
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        before = recorder.control_snapshot()
        classifier = OpenAIDecisionClassifier(
            RouterConfig(openai=OpenAIConfig(api_key="test-openai-key"))
        )
        provider_calls = 0

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            return (
                b'{"model":"gpt-6-luna","answers":[{"type":"choice",'
                b'"name":"classification","choice":"sku-2","probabilities":'
                b'[{"value":"sku-1","probability":0.1},'
                b'{"value":"sku-2","probability":0.88},'
                b'{"value":"__no_match__","probability":0.02}],"confidence":0.84}]}'
            )

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        with pytest.raises(ModelExhaustedError) as raised:
            await gateway.classify(
                request,
                [classifier],
                retry_policy=RetryPolicy(max_attempts=1),
            )
        snapshot = recorder.control_snapshot()
        assert provider_calls == 1
        assert isinstance(raised.value.__cause__, ModelResponseFormatError)
        assert snapshot.input_tokens == before.input_tokens
        assert snapshot.output_tokens == before.output_tokens
        assert snapshot.cost_micros == before.cost_micros
        assert snapshot.failed_model_attempts == before.failed_model_attempts + 1
    finally:
        reset_runtime_evidence(setup)


def test_native_budget_prices_separate_decisions_alias_and_generic_text_models() -> None:
    decisions_usage = UsageStats(input_tokens=1_000, output_tokens=1_000).estimate_cost(
        "openai/decisions/gpt-6-luna"
    )
    generic_openai_usage = UsageStats(input_tokens=1_000, output_tokens=1_000).estimate_cost(
        "gpt-6-luna"
    )
    jev_alias_usage = UsageStats(input_tokens=1_000, output_tokens=1_000).estimate_cost(
        "typesafe/jev-latest"
    )
    unknown_decisions_usage = UsageStats(input_tokens=1_000, output_tokens=1_000).estimate_cost(
        "openai/decisions/gpt-6-luna-preview"
    )

    assert decisions_usage.total_cost is not None
    assert math.isclose(decisions_usage.total_cost, 0.0001, rel_tol=1e-6, abs_tol=1e-12)
    assert generic_openai_usage.total_cost is not None
    assert math.isclose(generic_openai_usage.total_cost, 0.0006, rel_tol=1e-6, abs_tol=1e-12)
    assert jev_alias_usage.total_cost is not None
    assert math.isclose(jev_alias_usage.total_cost, 0.000042, rel_tol=1e-6, abs_tol=1e-12)
    assert unknown_decisions_usage.total_cost is None


@pytest.mark.anyio
async def test_gateway_preflights_and_records_native_classifier_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    trace_id = uuid4()
    config = RouterConfig(
        runtime_evidence_v1=True,
        task_dag_lifecycle_v1=True,
        verdict=VerdictSettings(mid_exec_enabled=True, max_cost_micros=1_000_000),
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
    setup = setup_runtime_evidence(
        token=token,
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=trace_id,
        project_config=project_config,
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    try:
        censor = get_active_router_censor()
        assert censor is not None
        assert censor.policy.max_cost_micros == 1_000_000
        recorder = get_active_run_recorder()
        assert recorder is not None
        budget_attempt_id = uuid4()
        recorder.record_model_start(
            budget_attempt_id,
            operation_name="typesafe/jev-1.13.0",
        )
        recorder.record_model_end(
            budget_attempt_id,
            status="succeeded",
            cost_micros=censor.policy.max_cost_micros,
        )
        before = recorder.control_snapshot()
        assert censor.recorder.control_snapshot().cost_micros == censor.policy.max_cost_micros

        classifier = JevClassifier(
            RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
        )
        fallback_model = StubLLM()
        provider_calls = 0

        async def post(_body: bytes) -> bytes:
            nonlocal provider_calls
            provider_calls += 1
            return (
                b'{"model":"jev-1.13.0","answers":{"classification":'
                b'{"type":"choice","choice":"sku-2","probabilities":'
                b'{"sku-1":0.1,"sku-2":0.88,"__no_match__":0.02},"confidence":0.84}}}'
            )

        monkeypatch.setattr(classifier, "_post", post)
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        with pytest.raises(ModelBudgetExceededError):
            await gateway.classify(
                _request(),
                [classifier, fallback_model],
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
            )

        assert provider_calls == 0
        assert fallback_model.requests == []
        after = recorder.control_snapshot()
        assert after.model_attempts == before.model_attempts + 1
        assert after.failed_model_attempts == before.failed_model_attempts + 1
        assert after.input_tokens == before.input_tokens
        assert after.output_tokens == before.output_tokens
        assert after.cost_micros == before.cost_micros
    finally:
        reset_runtime_evidence(setup)


@pytest.mark.anyio
async def test_gateway_preflights_structured_only_candidate_budget_before_provider_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cost_limit = 1_000_000
    setup = _setup_active_censor(monkeypatch, max_cost_micros=cost_limit)
    try:
        recorder = get_active_run_recorder()
        assert recorder is not None
        budget_attempt_id = uuid4()
        recorder.record_model_start(
            budget_attempt_id,
            operation_name="test/structured-fallback",
        )
        recorder.record_model_end(
            budget_attempt_id,
            status="succeeded",
            cost_micros=cost_limit,
        )
        before = recorder.control_snapshot()
        fallback = StubLLM()
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()),
            RunRecorderModelInvocationObserver(recorder),
        )

        with pytest.raises(ModelBudgetExceededError):
            await gateway.classify(
                _request(),
                [fallback],
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
            )

        after = recorder.control_snapshot()
        assert fallback.requests == []
        assert after.model_attempts == before.model_attempts + 1
        assert after.failed_model_attempts == before.failed_model_attempts + 1
        assert after.input_tokens == before.input_tokens
        assert after.output_tokens == before.output_tokens
        assert after.cost_micros == before.cost_micros
    finally:
        reset_runtime_evidence(setup)


def test_structured_fallback_declares_both_capabilities() -> None:
    fallback = StructuredOutputLLMClassifier(StubLLM())

    assert fallback.model_type is ModelType.CLASSIFIER
    assert fallback.model_capabilities == frozenset(
        {ModelCapability.CLASSIFICATION, ModelCapability.STRUCTURED_OUTPUT}
    )

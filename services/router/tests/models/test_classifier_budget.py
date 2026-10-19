"""Tests for native classifier invocation budget preflight and settlement."""

from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator
from typing import ClassVar
from uuid import uuid4

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult

from contextunity.router.core.config import RouterConfig, VerdictSettings
from contextunity.router.core.config.providers import OpenAIConfig, TypeSafeConfig
from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseClassifier, BaseLLM
from contextunity.router.modules.models.invocation_gateway import (
    ModelInvocationContext,
    ModelInvocationGateway,
    RunRecorderModelInvocationObserver,
)
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelBudgetExceededError,
    ModelCapability,
    ModelError,
    ModelExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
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


class StubLLM(BaseLLM):
    """Return one structured classification payload for fallback checks."""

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
        openai=OpenAIConfig(api_key="[REDACTED:API key param]"),
        typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]"),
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
                RouterConfig(openai=OpenAIConfig(api_key="[REDACTED:API key param]"))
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
                RouterConfig(typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]")),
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
            RouterConfig(typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]")),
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
            RouterConfig(typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]")),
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
            RouterConfig(typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]")),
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
            RouterConfig(typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]")),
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
            RouterConfig(openai=OpenAIConfig(api_key="[REDACTED:API key param]"))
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
            RouterConfig(typesafe=TypeSafeConfig(api_key="[REDACTED:API key param]")),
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

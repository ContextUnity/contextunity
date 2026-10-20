"""Public registry fallback behavior at the invocation-gateway boundary."""

import asyncio
from collections.abc import AsyncIterator
from typing import ClassVar

import pytest
from contextunity.core import ContextToken, ContextUnit
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.narrowing import as_json_dict
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from langchain_core.messages import HumanMessage
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.compiler.platform_tools import sql_visualizer
from contextunity.router.cortex.compiler.platform_tools.helpers import sql_planner, sql_verifier
from contextunity.router.cortex.types.state import require_graph_state
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseClassifier, BaseLLM, close_model_stream
from contextunity.router.modules.models.budget import BudgetManager
from contextunity.router.modules.models.invocation_gateway import (
    InvocationAttempt,
    ModelInvocationContext,
    ModelInvocationGateway,
    ModelInvocationObserver,
    ModelInvocationResult,
    SafeModelTelemetryRecord,
)
from contextunity.router.modules.models.pool_executor import ModelPoolCandidate
from contextunity.router.modules.models.registry import ModelRegistry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelCapability,
    ModelCapabilityError,
    ModelQuotaExhaustedError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    UsageStats,
)
from contextunity.router.modules.transformers import keyphrases as keyphrase_module
from contextunity.router.modules.transformers import ner as ner_module


class Provider(BaseLLM):
    def __init__(self) -> None:
        super().__init__(provider="test", model_name="fallback")

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        return ModelResponse(text="backup", raw_provider=self.provider_info)

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        yield TextDeltaEvent(delta="backup")
        yield FinalTextEvent(text="backup")


class Capture(ModelInvocationObserver):
    def __init__(self) -> None:
        self.started: list[InvocationAttempt] = []
        self.failed: list[SafeModelTelemetryRecord] = []
        self.succeeded: list[SafeModelTelemetryRecord] = []

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        del request
        self.started.append(attempt)

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        self.failed.append(record)

    async def on_succeeded(self, record: SafeModelTelemetryRecord, response: ModelResponse) -> None:
        del response
        self.succeeded.append(record)


def gateway(capture: ModelInvocationObserver) -> ModelInvocationGateway:
    return ModelInvocationGateway(
        AgenticGuidancePolicy(default_agentic_guidance_release()), capture
    )


@pytest.mark.asyncio
async def test_registry_pool_preserves_native_attempt_lineage() -> None:
    registry = ModelRegistry()

    @registry.register_llm("test", "primary")
    class Primary(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__()

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            raise ModelQuotaExhaustedError("quota", provider_info=self.provider_info)

    @registry.register_llm("test", "backup")
    class Backup(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__()

    _ = Primary, Backup
    capture = Capture()
    candidates = registry.resolve_llm_candidates(
        "test/primary", fallback_keys=["test/backup"], config=RouterConfig()
    )
    result = await gateway(capture).generate_pool(
        candidates,
        ModelRequest(),
        context=ModelInvocationContext.graph_llm_node(),
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
    )

    primary, backup = capture.started
    assert isinstance(result, ModelInvocationResult)
    assert result.response.text == "backup"
    assert primary.parent_attempt_id is None
    assert backup.parent_attempt_id is None
    assert primary.attempt_id != backup.attempt_id
    assert primary.invocation_id == backup.invocation_id


@pytest.mark.asyncio
async def test_registry_pool_retries_exactly_then_advances_to_next_candidate() -> None:
    registry = ModelRegistry()
    calls: list[str] = []

    @registry.register_llm("test", "rate-limited")
    class RateLimited(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="rate-limited")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("test/rate-limited")
            raise ModelRateLimitError("rate limited", provider_info=self.provider_info)

    @registry.register_llm("test", "backup")
    class Backup(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="backup")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("test/backup")
            return ModelResponse(text="backup", raw_provider=self.provider_info)

    _ = RateLimited, Backup
    capture = Capture()
    candidates = registry.resolve_llm_candidates(
        "test/rate-limited", fallback_keys=["test/backup"], config=RouterConfig()
    )
    result = await gateway(capture).generate_pool(
        candidates,
        ModelRequest(),
        context=ModelInvocationContext.platform_generation(),
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=2, backoff="none"),
    )

    assert isinstance(result, ModelInvocationResult)
    assert result.response.text == "backup"
    assert calls == ["test/rate-limited", "test/rate-limited", "test/backup"]
    assert [attempt.model_key for attempt in capture.started] == calls
    assert [record.model_key for record in capture.failed] == [
        "test/rate-limited",
        "test/rate-limited",
    ]
    assert [record.model_key for record in capture.succeeded] == ["test/backup"]


@pytest.mark.asyncio
async def test_registry_pool_parallel_returns_every_candidate_result_by_identity() -> None:
    registry = ModelRegistry()
    calls: list[str] = []
    failure = ModelCapabilityError("unsupported request", provider_info=None)

    @registry.register_llm("test", "parallel-good")
    class Good(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="parallel-good")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("test/parallel-good")
            return ModelResponse(text="good", raw_provider=self.provider_info)

    @registry.register_llm("test", "parallel-bad")
    class Bad(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="parallel-bad")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("test/parallel-bad")
            raise failure

    _ = Good, Bad
    capture = Capture()
    candidates = registry.resolve_llm_candidates(
        "test/parallel-good", fallback_keys=["test/parallel-bad"], config=RouterConfig()
    )
    result = await gateway(capture).generate_pool(
        candidates,
        ModelRequest(),
        context=ModelInvocationContext.platform_generation(),
        strategy="parallel",
        retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
    )

    assert isinstance(result, dict)
    assert set(result) == {"test/parallel-good", "test/parallel-bad"}
    good = result["test/parallel-good"]
    bad = result["test/parallel-bad"]
    assert isinstance(good, ModelInvocationResult)
    assert good.response.text == "good"
    assert bad is failure
    assert set(calls) == {"test/parallel-good", "test/parallel-bad"}
    assert {attempt.model_key for attempt in capture.started} == set(calls)
    assert [record.model_key for record in capture.succeeded] == ["test/parallel-good"]
    assert [record.model_key for record in capture.failed] == ["test/parallel-bad"]


@pytest.mark.asyncio
async def test_registry_pool_first_win_drains_cancelled_provider_attempt() -> None:
    registry = ModelRegistry()
    slow_started = asyncio.Event()
    slow_cancelled = asyncio.Event()

    @registry.register_llm("test", "slow")
    class Slow(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="slow")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            slow_started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                slow_cancelled.set()
                raise
            raise AssertionError("slow provider should only finish through cancellation")

    @registry.register_llm("test", "fast")
    class Fast(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="fast")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            await slow_started.wait()
            return ModelResponse(text="fast", raw_provider=self.provider_info)

    _ = Slow, Fast
    capture = Capture()
    candidates = registry.resolve_llm_candidates(
        "test/slow", fallback_keys=["test/fast"], config=RouterConfig()
    )
    result = await gateway(capture).generate_pool(
        candidates,
        ModelRequest(),
        context=ModelInvocationContext.platform_generation(),
        strategy="first_win",
        retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
    )

    assert isinstance(result, ModelInvocationResult)
    assert result.response.text == "fast"
    assert slow_cancelled.is_set()
    assert {attempt.model_key for attempt in capture.started} == {"test/slow", "test/fast"}
    assert [record.model_key for record in capture.succeeded] == ["test/fast"]
    assert [record.model_key for record in capture.failed] == ["test/slow"]
    assert capture.failed[0].status == "cancelled"


@pytest.mark.asyncio
async def test_registry_pool_charges_estimate_when_provider_spend_is_unknown() -> None:
    registry = ModelRegistry()
    provider_calls = 0
    failure = ModelCapabilityError("provider failed after dispatch", provider_info=None)

    @registry.register_llm("test", "unknown-spend")
    class UnknownSpendProvider(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="unknown-spend")

        def estimate_cost(self, request: ModelRequest) -> int:
            del request
            return 37

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            nonlocal provider_calls
            provider_calls += 1
            raise failure

    _ = UnknownSpendProvider
    capture = Capture()
    budget = BudgetManager(100)
    candidates = registry.resolve_llm_candidates("test/unknown-spend", config=RouterConfig())

    with pytest.raises(ModelCapabilityError) as caught:
        await gateway(capture).generate_pool(
            candidates,
            ModelRequest(),
            context=ModelInvocationContext.platform_generation(),
            strategy="fallback",
            retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
            budget_manager=budget,
        )

    assert caught.value is failure
    assert provider_calls == 1
    assert budget.spent_micros == 37
    assert budget.reserved_micros == 0
    assert [record.model_key for record in capture.failed] == ["test/unknown-spend"]


@pytest.mark.asyncio
async def test_pool_provider_result_retains_usage_details_and_settles_exact_spend_once() -> None:
    """Native provider usage details remain attached to one exact budget settlement."""
    registry = ModelRegistry()

    @registry.register_llm("openai", "gpt-6-luna")
    class OpenAIUsageProvider(BaseLLM):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config
            assert kwargs["api_key"] == "gateway-usage-test-key"
            super().__init__(provider="openai", model_name="gpt-6-luna")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            return ModelResponse(
                text='{"ok":true}',
                usage=UsageStats(
                    input_tokens=11,
                    output_tokens=7,
                    total_tokens=18,
                    total_cost=0.000021,
                    provider_details=ProviderUsageDetails(
                        schema_id="openai.responses.usage/v1",
                        values={"openai.cached_input_tokens": 5},
                    ),
                ),
                raw_provider=self.provider_info,
            )

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text='{"ok":true}')

    _ = OpenAIUsageProvider
    capture = Capture()
    budget = BudgetManager(100_000)
    candidates = registry.resolve_llm_candidates(
        "openai/gpt-6-luna", config=RouterConfig(), api_key="gateway-usage-test-key"
    )
    result = await gateway(capture).generate_pool(
        candidates,
        ModelRequest(),
        context=ModelInvocationContext.platform_generation(),
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
        budget_manager=budget,
    )

    assert isinstance(result, ModelInvocationResult)
    assert result.response.text == '{"ok":true}'
    assert len(capture.succeeded) == 1
    provider_record = capture.succeeded[0]
    assert provider_record.record_scope == "provider_attempt"
    assert provider_record.provider == "openai"
    assert provider_record.cost_micros == 21
    assert provider_record.provider_details is not None
    assert provider_record.provider_details.values == {"openai.cached_input_tokens": 5}
    assert budget.spent_micros == 21
    assert budget.reserved_micros == 0


@pytest.mark.asyncio
async def test_native_stream_close_cancels_one_provider_attempt() -> None:
    class Stream(Provider):
        def __init__(self) -> None:
            super().__init__()
            self.closed = False

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            try:
                yield TextDeltaEvent(delta="stream started")
                await asyncio.Event().wait()
            finally:
                self.closed = True

    model = Stream()
    capture = Capture()
    iterator = gateway(capture).stream(
        model,
        ModelRequest(),
        context=ModelInvocationContext.graph_llm_node(),
    )
    assert isinstance(await anext(iterator), TextDeltaEvent)
    (attempt,) = capture.started
    assert attempt.parent_attempt_id is None
    await close_model_stream(iterator)

    assert model.closed
    assert len(capture.failed) == 1
    assert capture.failed[0].attempt_id == attempt.attempt_id
    assert capture.failed[0].invocation_id == attempt.invocation_id
    assert capture.failed[0].status == "cancelled"
    assert capture.succeeded == []


@pytest.mark.asyncio
async def test_registry_candidate_execution_stops_after_fatal_provider_failure() -> None:
    """A fatal provider failure reaches the caller without starting backup I/O."""
    registry = ModelRegistry()
    calls: list[str] = []
    fatal = ModelCapabilityError("unsupported request", provider_info=None)

    @registry.register_llm("test", "fatal")
    class Primary(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="fatal")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("primary")
            raise fatal

    @registry.register_llm("test", "untouched")
    class Backup(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="untouched")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("backup")
            return ModelResponse(text="backup", raw_provider=self.provider_info)

    _ = Primary, Backup
    capture = Capture()
    candidates = registry.resolve_llm_candidates(
        "test/fatal", fallback_keys=["test/untouched"], config=RouterConfig()
    )
    caught: ModelCapabilityError | None = None
    try:
        await gateway(capture).generate_pool(
            candidates,
            ModelRequest(),
            context=ModelInvocationContext.platform_generation(),
            strategy="fallback",
            retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
        )
    except ModelCapabilityError as error:
        caught = error

    assert calls == ["primary"]
    assert caught is fatal
    assert [attempt.model_key for attempt in capture.started] == ["test/fatal"]
    assert [record.model_key for record in capture.failed] == ["test/fatal"]
    assert capture.succeeded == []


@pytest.mark.asyncio
async def test_native_classification_fatal_failure_does_not_start_llm_fallback() -> None:
    """Fatal native-classifier errors stop the ordered pool before LLM fallback I/O."""
    calls: list[str] = []
    fatal = ModelCapabilityError("unsupported classifier request", provider_info=None)

    class FatalClassifier(BaseClassifier):
        def __init__(self) -> None:
            super().__init__(provider="test", model_name="fatal-classifier")

        async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
            del request
            calls.append("native")
            raise fatal

    class Fallback(Provider):
        model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset(
            {ModelCapability.TEXT_GENERATION, ModelCapability.STRUCTURED_OUTPUT}
        )

        def __init__(self) -> None:
            super().__init__()
            self._model_name = "classification-fallback"
            self._model_key = "test/classification-fallback"

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            calls.append("fallback")
            return ModelResponse(
                text=(
                    '{"status":"selected","selected_option_id":"option-1","reason_code":"selected"}'
                ),
                raw_provider=self.provider_info,
            )

    request = ClassificationRequest.model_validate(
        {
            "subject": "item",
            "options": [{"option_id": "option-1", "description": "matching option"}],
        }
    )
    capture = Capture()

    with pytest.raises(ModelCapabilityError) as caught:
        await gateway(capture).classify(
            request,
            (FatalClassifier(), Fallback()),
            context=ModelInvocationContext.platform_generation(),
            retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
        )

    assert caught.value is fatal
    assert calls == ["native"]
    assert [record.model_key for record in capture.failed] == ["test/fatal-classifier"]
    assert capture.succeeded == []


@pytest.mark.asyncio
async def test_registry_candidate_receipts_reach_an_ordinary_observer() -> None:
    """Native provider attempts use the observer's normal lifecycle methods."""
    registry = ModelRegistry()
    requests: list[tuple[str, ModelRequest]] = []

    @registry.register_llm("test", "quota")
    class Primary(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="quota")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            requests.append(("primary", request))
            raise ModelQuotaExhaustedError("quota", provider_info=self.provider_info)

    @registry.register_llm("test", "observed")
    class Backup(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            BaseLLM.__init__(self, provider="test", model_name="observed")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            requests.append(("backup", request))
            return ModelResponse(text="backup", raw_provider=self.provider_info)

    _ = Primary, Backup
    capture = Capture()
    original = ModelRequest(system="discrete caller instructions")
    candidates = registry.resolve_llm_candidates(
        "test/quota", fallback_keys=["test/observed"], config=RouterConfig()
    )
    result = await gateway(capture).generate_pool(
        candidates,
        original,
        context=ModelInvocationContext.platform_generation(),
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
    )

    assert isinstance(result, ModelInvocationResult)
    assert result.response.text == "backup"
    assert [name for name, _ in requests] == ["primary", "backup"]
    assert requests[0][1] == requests[1][1]
    assert original == ModelRequest(system="discrete caller instructions")
    assert [record.model_key for record in capture.failed] == ["test/quota"]
    assert [record.model_key for record in capture.succeeded] == ["test/observed"]
    assert [attempt.model_key for attempt in capture.started] == ["test/quota", "test/observed"]


@pytest.mark.asyncio
async def test_sql_visualizer_resolves_tenant_config_and_unwraps_native_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public visualizer path resolves candidates and consumes the gateway response."""
    registry = ModelRegistry()
    resolved_configs: list[RouterConfig] = []
    resolved_tenants: list[str] = []
    generation_calls: list[str] = []

    class VisualizerProvider(BaseLLM):
        def __init__(
            self,
            config: RouterConfig,
            model_name: str,
            **kwargs: object,
        ) -> None:
            assert isinstance(config, RouterConfig)
            resolved_configs.append(config)
            del kwargs
            super().__init__(provider="test", model_name=model_name)

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            model_name = self.provider_info.model_name
            generation_calls.append(model_name)
            return ModelResponse(
                text='{"components":[{"type":"text","content":"native result"}]}',
                usage=UsageStats(input_tokens=7, output_tokens=3, total_cost=0.0),
                raw_provider=self.provider_info,
            )

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text="unused")

    registry.register_llm("test", "visualizer-primary")(VisualizerProvider)
    registry.register_llm("test", "visualizer-backup")(VisualizerProvider)
    resolve_candidates = registry.resolve_llm_candidates

    def record_candidate_resolution(
        key: str | None = None,
        *,
        fallback_keys: list[str] | None = None,
        config: RouterConfig | None = None,
        **kwargs: object,
    ) -> tuple[ModelPoolCandidate, ...]:
        tenant_id = kwargs.get("tenant_id")
        assert isinstance(tenant_id, str)
        resolved_tenants.append(tenant_id)
        return resolve_candidates(
            key,
            fallback_keys=fallback_keys,
            config=config,
            **kwargs,
        )

    monkeypatch.setattr(registry, "resolve_llm_candidates", record_candidate_resolution)
    monkeypatch.setattr(sql_visualizer, "model_registry", registry)
    node = sql_visualizer.make_visualizer_node(
        visualizer_prompt="Render the SQL result.",
        default_model_key="test/visualizer-primary",
        fallback_keys=["test/visualizer-backup"],
    )
    state = require_graph_state(
        {
            "__token__": ContextToken(
                token_id="visualizer-test",
                allowed_tenants=("tenant-visualizer",),
            ),
            "messages": [HumanMessage(content="Show the result.")],
            "metadata": {},
            "sql_result": {
                "columns": ["name"],
                "rows": [{"name": "example"}],
            },
        }
    )

    result = await node(state, RunnableConfig())

    assert resolved_tenants == ["tenant-visualizer"]
    assert len(resolved_configs) == 2
    assert all(isinstance(config, RouterConfig) for config in resolved_configs)
    assert generation_calls == ["visualizer-primary"]
    components = result.get("components")
    assert isinstance(components, list)
    assert components == [{"type": "text", "content": "native result"}]
    usage = as_json_dict(result.get("_token_usage"))
    assert usage.get("input_tokens") == 7
    assert usage.get("output_tokens") == 3
    assert usage.get("total_tokens") == 10


@pytest.mark.asyncio
async def test_sql_planner_and_verifier_use_native_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = ModelRegistry()
    generated_models: list[str] = []
    responses = {
        "planner": '{"sql":"SELECT 1","purpose":"test query","format":"table"}',
        "verifier": '{"valid":true,"issues":[]}',
    }

    class ConsumerProvider(BaseLLM):
        def __init__(self, config: RouterConfig, model_name: str, **kwargs: object) -> None:
            assert isinstance(config, RouterConfig)
            del kwargs
            super().__init__(provider="test", model_name=model_name)

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            model_name = self.provider_info.model_name
            generated_models.append(model_name)
            return ModelResponse(
                text=responses[model_name],
                usage=UsageStats(input_tokens=4, output_tokens=2, total_cost=0.0),
                raw_provider=self.provider_info,
            )

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text="unused")

    registry.register_llm("test", "planner")(ConsumerProvider)
    registry.register_llm("test", "verifier")(ConsumerProvider)
    monkeypatch.setattr(sql_planner, "model_registry", registry)
    monkeypatch.setattr(sql_verifier, "model_registry", registry)

    planner_state = require_graph_state(
        {
            "messages": [HumanMessage(content="Count the rows.")],
            "metadata": {},
            "dynamic": {
                "model_key": "test/planner",
                "planner_prompt": "Return SQL as json.",
            },
        }
    )
    planned = await sql_planner.plan_sql(planner_state, RunnableConfig())
    planned_dynamic = as_json_dict(planned.get("dynamic"))
    assert planned_dynamic.get("sql") == "SELECT 1"

    verifier_state = require_graph_state(
        {
            "messages": [HumanMessage(content="Count the rows.")],
            "metadata": {},
            "dynamic": {
                "model_key": "test/verifier",
                "verifier_prompt": "Check the SQL result.",
                "sql": "SELECT 1",
                "sql_result": {"columns": ["count"], "rows": [{"count": 1}], "row_count": 1},
            },
        }
    )
    verified = await sql_verifier.verify_sql(verifier_state, RunnableConfig())
    verified_dynamic = as_json_dict(verified.get("dynamic"))
    validation = as_json_dict(verified_dynamic.get("validation"))
    assert validation.get("valid") is True
    assert generated_models == ["planner", "verifier"]


@pytest.mark.asyncio
async def test_keyphrase_and_ner_transformers_use_native_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = ModelRegistry()
    generated_models: list[str] = []
    responses = {
        "keyphrases": '[{"text":"native model gateway","score":0.9}]',
        "ner": '[{"text":"Kyiv","entity_type":"LOC","start":0,"end":4,"confidence":0.9}]',
    }

    class ConsumerProvider(BaseLLM):
        def __init__(self, config: RouterConfig, model_name: str, **kwargs: object) -> None:
            assert isinstance(config, RouterConfig)
            del kwargs
            super().__init__(provider="test", model_name=model_name)

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            model_name = self.provider_info.model_name
            generated_models.append(model_name)
            return ModelResponse(
                text=responses[model_name],
                usage=UsageStats(input_tokens=4, output_tokens=2, total_cost=0.0),
                raw_provider=self.provider_info,
            )

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text="unused")

    registry.register_llm("test", "keyphrases")(ConsumerProvider)
    registry.register_llm("test", "ner")(ConsumerProvider)
    monkeypatch.setattr(keyphrase_module, "model_registry", registry)
    monkeypatch.setattr(ner_module, "model_registry", registry)
    keyphrase_transformer = keyphrase_module.KeyphraseTransformer()
    keyphrase_transformer.configure({"model": "test/keyphrases"})
    keyphrase_result = await keyphrase_transformer.transform(
        ContextUnit(payload={"content": "Native model gateways route structured responses."})
    )
    keyphrase_metadata = as_json_dict(keyphrase_result.payload.get("metadata"))
    assert keyphrase_metadata.get("keyphrase_texts") == ["native model gateway"]

    ner_transformer = ner_module.NERTransformer()
    ner_transformer.configure({"mode": "llm", "model": "test/ner"})
    ner_result = await ner_transformer.transform(
        ContextUnit(payload={"content": "Kyiv supports native model gateways."})
    )
    ner_metadata = as_json_dict(ner_result.payload.get("metadata"))
    assert ner_metadata.get("ner_entities") == [
        {
            "text": "Kyiv",
            "entity_type": "LOC",
            "start": 0,
            "end": 4,
            "confidence": 0.9,
            "source": "llm",
        }
    ]
    assert generated_models == ["keyphrases", "ner"]


pytestmark = pytest.mark.ordinary

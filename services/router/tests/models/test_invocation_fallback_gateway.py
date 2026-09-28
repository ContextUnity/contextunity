"""Public registry fallback behavior at the invocation-gateway boundary."""

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

import pytest
from contextunity.core.sdk.provider_usage import ProviderUsageDetails

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.invocation_gateway import (
    InvocationAttempt,
    ModelInvocationContext,
    ModelInvocationGateway,
    ModelInvocationObserver,
    SafeModelTelemetryRecord,
)
from contextunity.router.modules.models.registry import ModelRegistry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelQuotaExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    UsageStats,
)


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

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        return self


@runtime_checkable
class ClosableStream(Protocol):
    async def aclose(self) -> None: ...


def gateway(capture: Capture) -> ModelInvocationGateway:
    return ModelInvocationGateway(
        AgenticGuidancePolicy(default_agentic_guidance_release()), capture
    )


@pytest.mark.asyncio
async def test_public_registry_fallback_preserves_logical_and_child_attempt_lineage() -> None:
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
    fallback = registry.get_llm_with_fallback(
        "test/primary", fallback_keys=["test/backup"], config=RouterConfig()
    )
    result = await gateway(capture).generate(
        fallback, ModelRequest(), context=ModelInvocationContext.graph_llm_node()
    )

    logical, primary, backup = capture.started
    assert result.response.text == "backup"
    assert primary.parent_attempt_id == backup.parent_attempt_id == logical.attempt_id
    assert primary.invocation_id == backup.invocation_id == logical.invocation_id


@pytest.mark.asyncio
async def test_fallback_logical_receipt_omits_provider_specific_usage_details() -> None:
    """The child validates OpenAI details while the logical wrapper stays provider-neutral."""
    registry = ModelRegistry()

    @registry.register_llm("openai", "with-usage")
    class OpenAIUsageProvider(BaseLLM):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__(provider="openai", model_name="with-usage")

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
    fallback = registry.get_llm_with_fallback(
        "openai/with-usage", fallback_keys=[], config=RouterConfig(), budget_usd=0.05
    )
    result = await gateway(capture).generate(
        fallback, ModelRequest(), context=ModelInvocationContext.platform_generation()
    )

    assert result.response.text == '{"ok":true}'
    assert {record.record_scope for record in capture.succeeded} == {
        "provider_attempt",
        "logical_invocation",
    }
    provider_record = next(
        record for record in capture.succeeded if record.record_scope == "provider_attempt"
    )
    logical_record = next(
        record for record in capture.succeeded if record.record_scope == "logical_invocation"
    )
    assert provider_record.provider == "openai"
    assert provider_record.provider_details is not None
    assert logical_record.provider == "fallback"
    assert logical_record.provider_details is None


@pytest.mark.asyncio
async def test_public_fallback_stream_close_cancels_logical_and_child_attempts() -> None:
    registry = ModelRegistry()

    @registry.register_llm("test", "stream")
    class Stream(Provider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__()

    _ = Stream
    capture = Capture()
    iterator = gateway(capture).stream(
        registry.get_llm_with_fallback("test/stream", config=RouterConfig()),
        ModelRequest(),
        context=ModelInvocationContext.graph_llm_node(),
    )
    assert isinstance(await anext(iterator), TextDeltaEvent)
    assert isinstance(iterator, ClosableStream)
    logical, child = capture.started
    assert child.parent_attempt_id == logical.attempt_id
    assert child.invocation_id == logical.invocation_id
    await iterator.aclose()
    assert len(capture.failed) == 2
    failures = {record.record_scope: record for record in capture.failed}
    assert set(failures) == {
        "logical_invocation",
        "provider_attempt",
    }
    assert {record.status for record in failures.values()} == {"cancelled"}
    assert failures["logical_invocation"].attempt_id == logical.attempt_id
    assert failures["provider_attempt"].attempt_id == child.attempt_id
    assert {record.invocation_id for record in failures.values()} == {logical.invocation_id}


pytestmark = pytest.mark.ordinary

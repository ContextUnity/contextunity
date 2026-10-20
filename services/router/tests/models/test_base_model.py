"""Public contracts for the Router's typed base LLM model."""

from __future__ import annotations

from collections.abc import AsyncIterator
from inspect import isabstract

import httpx
import pytest
from contextunity.core.manifest.router import RetryPolicy

from contextunity.router.modules.models.base import AsyncClosableModelStream, BaseLLM
from contextunity.router.modules.models.types import (
    AudioPart,
    ImagePart,
    ModelAuthenticationError,
    ModelCapabilities,
    ModelRateLimitError,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
    VideoPart,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [401, 403])
async def test_provider_authentication_failure_is_typed_and_never_retried(status_code: int) -> None:
    request = httpx.Request("POST", "https://provider.example/generate")
    upstream_request = httpx.Request("POST", "https://provider.example/upstream")
    upstream_error = httpx.HTTPStatusError(
        "transient upstream failure",
        request=upstream_request,
        response=httpx.Response(503, request=upstream_request),
    )
    error = httpx.HTTPStatusError(
        "credentials rejected",
        request=request,
        response=httpx.Response(status_code, request=request),
    )
    error.__cause__ = upstream_error
    model = ControlledModel(failures=(error,))
    policy = RetryPolicy(max_attempts=3, base_delay_ms=0)

    with pytest.raises(ModelAuthenticationError) as captured:
        await model.generate(ModelRequest(parts=[TextPart(text="probe")]), retry_policy=policy)

    assert captured.value.__cause__ is error
    assert not model.is_retryable(captured.value, policy)
    assert model.attempts == 1


class ControlledModel(BaseLLM):
    """Provider-shaped model whose public behavior is selected at construction."""

    def __init__(
        self,
        *,
        capabilities: ModelCapabilities | None = None,
        failures: tuple[Exception, ...] = (),
        response_text: str | None = None,
        usage: UsageStats | None = None,
        stream_events: tuple[ModelStreamEvent, ...] = (),
    ) -> None:
        super().__init__(provider="controlled", model_name="gpt-6-luna")
        self.capability_map = capabilities or ModelCapabilities(supports_text=True)
        self.failures = failures
        self.response_text = response_text
        self.usage = usage
        self.stream_events = stream_events
        self.requests: list[ModelRequest] = []
        self.attempts = 0
        self.stream_closed = False

    @property
    def capabilities(self) -> ModelCapabilities:
        return self.capability_map

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        attempt = self.attempts
        self.attempts += 1
        if attempt < len(self.failures):
            raise self.failures[attempt]
        return ModelResponse(
            text=self.response_text or request.to_text_prompt(include_system=True),
            usage=self.usage,
            raw_provider=self.provider_info,
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        self.requests.append(request)
        try:
            for event in self.stream_events:
                yield event
        finally:
            self.stream_closed = True


def request() -> ModelRequest:
    return ModelRequest(parts=[TextPart(text="bounded input")])


@pytest.mark.asyncio
async def test_abstract_llm_identity_and_generation_contract_are_separate() -> None:
    assert isabstract(BaseLLM)
    model = ControlledModel()
    response = await model.generate(request())

    assert model.model_key == "controlled/gpt-6-luna"
    assert model.provider_info.provider == "controlled"
    assert response.text == "bounded input"
    assert model.get_token_count("one two") == 2


def test_capability_map_filters_modalities_and_text_projection() -> None:
    model = ControlledModel(
        capabilities=ModelCapabilities(
            supports_image=True,
            supports_audio=True,
            supports_video=True,
        )
    )
    text_only = ControlledModel()
    multimodal_request = ModelRequest(
        system="system guidance",
        parts=[
            TextPart(text="user text"),
            ImagePart(mime="image/png", data_b64="AA=="),
            AudioPart(mime="audio/wav", data_b64="AA=="),
            VideoPart(mime="video/mp4", data_b64="AA=="),
        ],
    )
    assert model.capabilities.supports(multimodal_request.required_modalities())
    assert text_only.capabilities.supports({"text"})
    assert not text_only.capabilities.supports({"image"})
    assert not text_only.capabilities.supports({"audio"})
    assert not text_only.capabilities.supports({"video"})
    assert multimodal_request.to_text_prompt(include_system=True) == "system guidance\n\nuser text"


@pytest.mark.asyncio
async def test_public_generation_forwards_request_and_honors_retry_attempt_budget() -> None:
    retryable = ModelRateLimitError("limited", provider_info=None)
    successful = ControlledModel(failures=(retryable,))
    response = await successful.generate(
        request(),
        retry_policy=RetryPolicy(max_attempts=2, backoff="none", retry_on=["rate_limit"]),
    )
    exhausted = ControlledModel(failures=(retryable, retryable))
    with pytest.raises(ModelRateLimitError):
        await exhausted.generate(
            request(),
            retry_policy=RetryPolicy(max_attempts=2, backoff="none", retry_on=["rate_limit"]),
        )
    assert response.text == "bounded input"
    assert successful.requests == [request(), request()]
    assert successful.attempts == 2
    assert exhausted.attempts == 2


@pytest.mark.asyncio
async def test_public_generation_rejects_malformed_json_response() -> None:
    model = ControlledModel(response_text="not json")
    with pytest.raises(ModelResponseFormatError):
        await model.generate(
            ModelRequest(parts=[TextPart(text="return JSON")], response_format="json_object")
        )
    assert model.attempts == 1


@pytest.mark.asyncio
async def test_public_generation_enriches_usage_cost() -> None:
    usage = UsageStats(input_tokens=1_000_000, output_tokens=2_000_000)
    response = await ControlledModel(usage=usage).generate(request())
    assert response.usage is usage
    assert response.usage is not None
    assert response.usage.total_cost == 1.70


@pytest.mark.asyncio
async def test_stream_closes_delegate_and_enriches_usage_cost() -> None:
    early_usage = UsageStats(input_tokens=1_000_000, output_tokens=1_000_000)
    early_model = ControlledModel(
        stream_events=(TextDeltaEvent(delta="first"), UsageEvent(usage=early_usage)),
    )
    consumer = early_model.stream(request())
    first_event = await anext(consumer)
    assert isinstance(consumer, AsyncClosableModelStream)
    await consumer.aclose()
    assert isinstance(first_event, TextDeltaEvent)
    assert early_model.stream_closed
    assert early_model.requests == [request()]
    assert early_usage.total_cost is None
    usage = UsageStats(input_tokens=1_000_000, output_tokens=1_000_000)
    model = ControlledModel(
        stream_events=(TextDeltaEvent(delta="first"), UsageEvent(usage=usage)),
    )
    events = [event async for event in model.stream(request())]

    assert isinstance(events[0], TextDeltaEvent)
    assert isinstance(events[1], UsageEvent)
    assert model.stream_closed
    assert model.requests == [request()]
    assert usage.total_cost == 0.95


pytestmark = pytest.mark.ordinary

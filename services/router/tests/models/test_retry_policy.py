"""Observable retry policy contracts through BaseLLM's public API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence

import pytest
from contextunity.core.manifest.router import RetryPolicy

from contextunity.router.modules.models import base as model_base
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelQuotaExhaustedError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
    ModelTimeoutError,
    ProviderInfo,
    TextPart,
    UsageStats,
)


class ScriptedLLM(BaseLLM):
    """A typed provider seam whose public result is selected at construction."""

    def __init__(self, outcomes: Sequence[ModelResponse | Exception]) -> None:
        super().__init__(provider="test", model_name="retry")
        self.outcomes = tuple(outcomes)
        self.calls = 0

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        yield FinalTextEvent(text="unused")


class DeterministicScheduler:
    """Injected retry scheduler with a monotonic clock and no wall-clock waits."""

    def __init__(self) -> None:
        self.delays: list[float] = []
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        self.delays.append(delay)
        self.now += delay


def _request() -> ModelRequest:
    return ModelRequest(parts=[TextPart(text="bounded input")])


def _response() -> ModelResponse:
    return ModelResponse(
        text="accepted",
        usage=UsageStats(input_tokens=10, output_tokens=5),
        raw_provider=ProviderInfo(provider="test", model_name="retry", model_key="test/retry"),
    )


def test_defaults_admit_network_timeout_and_rate_limit_only() -> None:
    policy = RetryPolicy()
    assert policy.max_attempts == 2
    assert {"network", "timeout", "rate_limit"} <= set(policy.retry_on)
    assert "response_format" not in policy.retry_on


@pytest.mark.asyncio
async def test_rate_limit_retries_and_returns_second_provider_result() -> None:
    model = ScriptedLLM([ModelRateLimitError("rate limit", provider_info=None), _response()])

    result = await model.generate(
        _request(),
        retry_policy=RetryPolicy(max_attempts=2, backoff="none", retry_on=["rate_limit"]),
    )

    assert result.text == "accepted"
    assert model.calls == 2


@pytest.mark.asyncio
async def test_fixed_backoff_schedules_each_public_retry_at_the_declared_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduler = DeterministicScheduler()
    monkeypatch.setattr(asyncio, "sleep", scheduler.sleep)
    monkeypatch.setattr(model_base.time, "monotonic", scheduler.monotonic)
    model = ScriptedLLM(
        [
            ModelRateLimitError("rate limit", provider_info=None),
            ModelRateLimitError("rate limit", provider_info=None),
            _response(),
        ]
    )

    result = await model.generate(
        _request(),
        retry_policy=RetryPolicy(
            max_attempts=3,
            backoff="fixed",
            base_delay_ms=125,
            max_delay_ms=125,
            retry_on=["rate_limit"],
        ),
    )

    assert result.text == "accepted"
    assert model.calls == 3
    assert scheduler.delays == [0.125, 0.125]


@pytest.mark.asyncio
async def test_exponential_backoff_schedules_capped_delays_through_public_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduler = DeterministicScheduler()
    monkeypatch.setattr(asyncio, "sleep", scheduler.sleep)
    monkeypatch.setattr(model_base.time, "monotonic", scheduler.monotonic)
    model = ScriptedLLM(
        [
            ModelRateLimitError("rate limit", provider_info=None),
            ModelRateLimitError("rate limit", provider_info=None),
            ModelRateLimitError("rate limit", provider_info=None),
            _response(),
        ]
    )

    result = await model.generate(
        _request(),
        retry_policy=RetryPolicy(
            max_attempts=4,
            backoff="exponential",
            base_delay_ms=100,
            max_delay_ms=250,
            retry_on=["rate_limit"],
        ),
    )

    assert result.text == "accepted"
    assert model.calls == 4
    assert scheduler.delays == [0.1, 0.2, 0.25]


@pytest.mark.asyncio
async def test_quota_error_is_not_misclassified_as_retryable() -> None:
    model = ScriptedLLM([ModelQuotaExhaustedError("quota", provider_info=None)])

    with pytest.raises(ModelQuotaExhaustedError):
        await model.generate(
            _request(),
            retry_policy=RetryPolicy(max_attempts=3, backoff="none", retry_on=["rate_limit"]),
        )

    assert model.calls == 1


@pytest.mark.asyncio
async def test_response_format_error_requires_explicit_retry_policy() -> None:
    model = ScriptedLLM([ModelResponseFormatError("malformed", provider_info=None)])

    with pytest.raises(ModelResponseFormatError):
        await model.generate(_request(), retry_policy=RetryPolicy(max_attempts=2, backoff="none"))

    assert model.calls == 1


@pytest.mark.asyncio
async def test_retry_timeout_budget_rejects_before_second_provider_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduler = DeterministicScheduler()
    monkeypatch.setattr(model_base.time, "monotonic", scheduler.monotonic)

    class TimeoutBudgetLLM(ScriptedLLM):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            self.calls += 1
            scheduler.now = 2.0
            raise ModelTimeoutError("timeout", provider_info=None)

    model = TimeoutBudgetLLM([])

    with pytest.raises(ModelTimeoutError):
        await model.generate(
            _request(),
            retry_policy=RetryPolicy(
                max_attempts=10,
                backoff="none",
                retry_on=["timeout"],
                timeout_sec=1.0,
            ),
        )

    assert model.calls == 1


pytestmark = pytest.mark.ordinary

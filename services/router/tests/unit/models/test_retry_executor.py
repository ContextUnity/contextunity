"""Observable retry behavior through the candidate execution seam."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from types import ModuleType
from typing import cast

import httpx
import pytest
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import TypeSafeConfig
from contextunity.router.modules.models.base import BaseClassifier, BaseLLM, BaseModel
from contextunity.router.modules.models.classifier import jev as jev_classifier
from contextunity.router.modules.models.classifier import openai as openai_decisions
from contextunity.router.modules.models.classifier import subq as subq_classifier
from contextunity.router.modules.models.classifier.jev import JevClassifier
from contextunity.router.modules.models.classifier.openai import OpenAIDecisionClassifier
from contextunity.router.modules.models.classifier.subq import SubQClassifier
from contextunity.router.modules.models.llm import jevai as jev_llm
from contextunity.router.modules.models.llm.jevai import JevAILLM
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.retry_executor import RetryExecutor
from contextunity.router.modules.models.types import (
    ModelBudgetExceededError,
    ModelCapabilityError,
    ModelError,
    ModelQuotaExhaustedError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
    ModelTimeoutError,
    TextPart,
)


def _http_status_error(status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://provider.test/generate")
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(
        f"provider returned HTTP {status_code}",
        request=request,
        response=response,
    )


class _TestLLM(BaseLLM):
    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        raise NotImplementedError

    def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request

        async def empty_stream() -> AsyncIterator[ModelStreamEvent]:
            if False:
                yield cast(ModelStreamEvent, None)

        return empty_stream()


class _TestClassifier(BaseClassifier):
    async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
        del request
        raise NotImplementedError


class _RetryTrackingModel(BaseModel):
    def __init__(self) -> None:
        super().__init__(provider="test", model_name="control-flow")
        self.retry_checks = 0

    def is_retryable(self, error: Exception, policy: RetryPolicy) -> bool:
        self.retry_checks += 1
        return True


class _Clock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


def _retry_policy(*, max_attempts: int, timeout_sec: float = 30.0) -> RetryPolicy:
    return RetryPolicy(
        max_attempts=max_attempts,
        backoff="none",
        base_delay_ms=1_000,
        max_delay_ms=1_000,
        retry_on=["rate_limit", "timeout", "network"],
        timeout_sec=timeout_sec,
    )


def _classification_request() -> ClassificationRequest:
    return ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "context": "size M",
            "instructions": "Match the offer to the same catalogue item.",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )


def _provider_response(provider: str) -> dict[str, object]:
    if provider == "openai":
        return {
            "model": "gpt-6-luna",
            "answers": [
                {
                    "type": "choice",
                    "name": "classification",
                    "choice": "sku-2",
                    "probabilities": [
                        {"value": "sku-1", "probability": 0.1},
                        {"value": "sku-2", "probability": 0.88},
                        {"value": "__no_match__", "probability": 0.02},
                    ],
                    "confidence": 0.84,
                }
            ],
            "usage": {"input_tokens": 50, "output_tokens": 2},
        }
    if provider == "subq":
        return {
            "model": "subq-snap-preview",
            "answers": {
                "classification": {
                    "type": "choice",
                    "choice": "sku-2",
                    "probabilities": {"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02},
                    "confidence": 0.84,
                }
            },
            "usage": {"input_tokens": 50, "output_tokens": 2},
        }
    return {
        "model": "jev-1.13.0",
        "answers": {
            "classification": {
                "type": "choice",
                "choice": "sku-2",
                "probabilities": {"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02},
                "confidence": 0.84,
            }
        },
        "usage": {"input_tokens": 50, "output_tokens": 2},
    }


def _install_mock_transport(
    monkeypatch: pytest.MonkeyPatch,
    module: ModuleType,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    client_type = httpx.AsyncClient
    transport = httpx.MockTransport(handler)

    def build_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return client_type(
            transport=transport,
            timeout=timeout,
            follow_redirects=follow_redirects,
        )

    monkeypatch.setattr(getattr(module, "httpx"), "AsyncClient", build_client)


def _provider_call(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[BaseModel, Callable[[], Awaitable[object]]]:
    provider_modules: dict[str, ModuleType] = {
        "jev-classifier": jev_classifier,
        "openai": openai_decisions,
        "subq": subq_classifier,
        "jev-llm": jev_llm,
    }
    _install_mock_transport(monkeypatch, provider_modules[provider], handler)
    config = RouterConfig(typesafe=TypeSafeConfig(api_key="test-typesafe-key"))
    request = _classification_request()
    single_attempt = _retry_policy(max_attempts=1)

    if provider == "jev-classifier":
        model = JevClassifier(config, api_key="test-typesafe-key")

        async def invoke() -> object:
            return await model.classify_with_usage(request, retry_policy=single_attempt)

        return model, invoke

    if provider == "openai":
        model = OpenAIDecisionClassifier(config, api_key="test-openai-key")

        async def invoke() -> object:
            return await model.classify_with_usage(request, retry_policy=single_attempt)

        return model, invoke

    if provider == "subq":
        model = SubQClassifier(config, api_key="test-subq-key")

        async def invoke() -> object:
            return await model.classify_with_usage(request, retry_policy=single_attempt)

        return model, invoke

    model = model_registry.create_llm("typesafe/jev-1.13.0", config=config)
    assert isinstance(model, JevAILLM)
    envelope = json.dumps(
        {
            "instructions": "Choose the best authorized option.",
            "request": request.model_dump(mode="json"),
        }
    )
    model_request = ModelRequest(parts=[TextPart(text=envelope)])

    async def invoke() -> object:
        return await model.generate(model_request, retry_policy=single_attempt)

    return model, invoke


class _ControlFlowSignal(BaseException):
    """Stand in for process-control exceptions such as KeyboardInterrupt."""


@pytest.mark.asyncio
async def test_retry_executor_classifies_model_errors_and_caps_full_jitter() -> None:
    model = BaseModel(provider="test", model_name="retry")
    outcomes: list[Exception | str] = [
        ModelRateLimitError("rate limited", provider_info=None),
        _http_status_error(429),
        _http_status_error(503),
        ModelTimeoutError("provider timed out", provider_info=None),
        "accepted",
    ]
    attempt_count = 0
    jitter_bounds: list[tuple[float, float]] = []
    delays: list[float] = []
    jitter_samples = iter((0.025, 0.15, 0.225, 0.2))

    async def invoke() -> str:
        nonlocal attempt_count
        outcome = outcomes[attempt_count]
        attempt_count += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def uniform(lower: float, upper: float) -> float:
        jitter_bounds.append((lower, upper))
        sample = next(jitter_samples)
        assert lower <= sample <= upper
        return sample

    async def sleep(delay: float) -> None:
        delays.append(delay)

    executor = RetryExecutor(sleep=sleep, uniform=uniform, monotonic=lambda: 0.0)
    policy = RetryPolicy(
        max_attempts=5,
        backoff="exponential",
        base_delay_ms=100,
        max_delay_ms=250,
        retry_on=["rate_limit", "timeout", "network"],
    )

    try:
        result = await executor.execute(model=model, operation=invoke, policy=policy)
    except Exception as error:
        result = error

    assert result == "accepted", "a retryable provider error escaped before the candidate succeeded"
    assert attempt_count == 5
    assert jitter_bounds == [(0.0, 0.1), (0.0, 0.2), (0.0, 0.25), (0.0, 0.25)]
    assert delays == [0.025, 0.15, 0.225, 0.2]

    for fatal_error in (
        ModelQuotaExhaustedError("billing quota exhausted", provider_info=None),
        ModelBudgetExceededError("request budget exceeded", provider_info=None),
        ModelCapabilityError("candidate lacks the required capability", provider_info=None),
        ModelResponseFormatError("provider returned invalid response format", provider_info=None),
        _http_status_error(400),
        _http_status_error(401),
        _http_status_error(403),
    ):
        fatal_attempts = 0

        async def fail_fatally(error: Exception = fatal_error) -> str:
            nonlocal fatal_attempts
            fatal_attempts += 1
            raise error

        with pytest.raises(type(fatal_error)):
            await executor.execute(model=model, operation=fail_fatally, policy=policy)

        assert fatal_attempts == 1

    assert len(delays) == 4
    assert len(jitter_bounds) == 4


@pytest.mark.parametrize("model_type", [BaseModel, _TestLLM, _TestClassifier])
def test_model_retry_classification_matrix(model_type: type[BaseModel]) -> None:
    model = model_type(provider="test", model_name="classification")
    policy = RetryPolicy(
        max_attempts=3,
        backoff="exponential",
        base_delay_ms=100,
        max_delay_ms=250,
        retry_on=["rate_limit", "timeout", "network", "response_format"],
    )

    for transient_error in (
        ModelRateLimitError("typed rate limit", provider_info=None),
        _http_status_error(429),
        _http_status_error(503),
        _http_status_error(599),
        ModelTimeoutError("typed timeout", provider_info=None),
        httpx.TimeoutException("transport timeout"),
    ):
        assert model.is_retryable(transient_error, policy), type(transient_error).__name__

    for fatal_error in (
        ModelQuotaExhaustedError("billing quota exhausted", provider_info=None),
        ModelBudgetExceededError("request budget exceeded", provider_info=None),
        ModelCapabilityError("candidate lacks the required capability", provider_info=None),
        ModelResponseFormatError("response schema validation failed", provider_info=None),
        _http_status_error(400),
        _http_status_error(401),
        _http_status_error(403),
        _http_status_error(404),
        _http_status_error(422),
    ):
        assert not model.is_retryable(fatal_error, policy), type(fatal_error).__name__

    for cause in (
        httpx.ReadTimeout("wrapped timeout"),
        httpx.ConnectError(
            "wrapped network failure",
            request=httpx.Request("GET", "https://provider.test"),
        ),
        _http_status_error(503),
    ):
        try:
            raise ModelError("provider wrapper", provider_info=None) from cause
        except ModelError as wrapped_error:
            assert model.is_retryable(wrapped_error, policy), type(cause).__name__

    unknown_cause = httpx.RequestError(
        "unknown request failure",
        request=httpx.Request("GET", "https://provider.test"),
    )
    try:
        raise ModelError("provider wrapper", provider_info=None) from unknown_cause
    except ModelError as wrapped_error:
        assert not model.is_retryable(wrapped_error, policy)

    try:
        raise ModelError("provider wrapper", provider_info=None) from _http_status_error(400)
    except ModelError as wrapped_error:
        assert not model.is_retryable(wrapped_error, policy)

    try:
        raise ModelResponseFormatError("schema failure", provider_info=None) from httpx.ReadTimeout(
            "wrapped timeout"
        )
    except ModelResponseFormatError as schema_error:
        assert not model.is_retryable(schema_error, policy)


@pytest.mark.asyncio
@pytest.mark.parametrize("max_attempts", [1, 3])
async def test_retry_executor_exhaustion_counts_total_attempts_and_reraises_last_error(
    max_attempts: int,
) -> None:
    model = BaseModel(provider="test", model_name="exhaustion")
    errors = [
        ModelRateLimitError(f"rate limited at attempt {attempt}", provider_info=None)
        for attempt in range(max_attempts)
    ]
    attempt_count = 0

    async def invoke() -> str:
        nonlocal attempt_count
        error = errors[attempt_count]
        attempt_count += 1
        raise error

    async def unexpected_sleep(_: float) -> None:
        pytest.fail("backoff='none' must not sleep")

    def unexpected_uniform(_: float, __: float) -> float:
        pytest.fail("backoff='none' must not sample jitter")

    policy = RetryPolicy(
        max_attempts=max_attempts,
        backoff="none",
        base_delay_ms=100,
        max_delay_ms=250,
        retry_on=["rate_limit"],
    )

    with pytest.raises(ModelRateLimitError) as raised:
        await RetryExecutor(
            sleep=unexpected_sleep,
            uniform=unexpected_uniform,
            monotonic=lambda: 0.0,
        ).execute(
            model=model,
            operation=invoke,
            policy=policy,
        )

    assert attempt_count == max_attempts
    assert raised.value is errors[-1]


def test_exponential_delay_cap_remains_bounded_for_large_retry_indices() -> None:
    policy = RetryPolicy(
        max_attempts=10,
        backoff="exponential",
        base_delay_ms=30_000,
        max_delay_ms=60_000,
        retry_on=["rate_limit"],
    )

    delay_cap = cast(
        Callable[[RetryPolicy, int], float],
        getattr(RetryExecutor, "_delay_cap_seconds"),
    )
    assert delay_cap(policy, 0) == 30.0
    assert delay_cap(policy, 1) == 60.0
    assert delay_cap(policy, 10_000) == 60.0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "signal",
    [asyncio.CancelledError("operation cancelled"), _ControlFlowSignal("process control")],
    ids=["cancellation", "process-control"],
)
async def test_retry_executor_propagates_baseexceptions_without_classification_or_retry(
    signal: BaseException,
) -> None:
    model = _RetryTrackingModel()
    attempt_count = 0

    async def invoke() -> str:
        nonlocal attempt_count
        attempt_count += 1
        raise signal

    async def unexpected_sleep(_: float) -> None:
        pytest.fail("BaseException must propagate without backoff")

    def unexpected_uniform(_: float, __: float) -> float:
        pytest.fail("BaseException must propagate without jitter")

    with pytest.raises(type(signal)) as raised:
        await RetryExecutor(
            sleep=unexpected_sleep,
            uniform=unexpected_uniform,
            monotonic=lambda: 0.0,
        ).execute(
            model=model,
            operation=invoke,
            policy=RetryPolicy(max_attempts=3),
        )

    assert raised.value is signal
    assert attempt_count == 1
    assert model.retry_checks == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["jev-classifier", "openai", "subq", "jev-llm"])
async def test_public_provider_call_retries_http_5xx_then_succeeds(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    statuses = iter((503, 200))
    request_count = 0

    def respond(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        status = next(statuses)
        if status == 503:
            return httpx.Response(status)
        provider_name = provider.removesuffix("-classifier").removesuffix("-llm")
        return httpx.Response(status, json=_provider_response(provider_name))

    model, operation = _provider_call(provider, monkeypatch, respond)
    clock = _Clock()
    executor = RetryExecutor(
        sleep=lambda _: asyncio.sleep(0),
        uniform=lambda _lower, _upper: 0.0,
        monotonic=clock,
    )

    result = await executor.execute(
        model=model,
        operation=operation,
        policy=_retry_policy(max_attempts=2),
    )

    assert result is not None
    assert request_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["jev-classifier", "openai", "subq", "jev-llm"])
async def test_public_provider_call_preserves_http_5xx_status_as_model_error_cause(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_count = 0

    def fail(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(503)

    _, operation = _provider_call(provider, monkeypatch, fail)

    with pytest.raises(ModelError) as raised:
        await operation()

    status_error = raised.value.__cause__
    assert isinstance(status_error, httpx.HTTPStatusError)
    assert status_error.response.status_code == 503
    assert status_error.request.headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert request_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_kind", ["timeout", "request"])
async def test_jevai_redacts_authorization_from_wrapped_transport_error(
    failure_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_requests: list[httpx.Request] = []

    def fail(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        if failure_kind == "timeout":
            raise httpx.ReadTimeout("provider timed out", request=request)
        raise httpx.RequestError("provider request failed", request=request)

    _, operation = _provider_call("jev-llm", monkeypatch, fail)

    with pytest.raises(ModelError) as raised:
        await operation()

    cause = raised.value.__cause__
    assert isinstance(cause, httpx.RequestError)
    assert cause.request.headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert captured_requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"


@pytest.mark.asyncio
async def test_jevai_preserves_authorization_on_successful_transport_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json=_provider_response("jev"))

    _, operation = _provider_call("jev-llm", monkeypatch, respond)

    await operation()

    assert captured_requests[0].headers["Authorization"] == "Bearer test-typesafe-key"


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["jev-classifier", "openai", "subq", "jev-llm"])
async def test_public_provider_call_treats_http_400_as_fatal(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_count = 0

    def reject(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(400)

    model, operation = _provider_call(provider, monkeypatch, reject)
    executor = RetryExecutor(
        sleep=lambda _: asyncio.sleep(0),
        uniform=lambda _lower, _upper: 0.0,
        monotonic=lambda: 0.0,
    )

    with pytest.raises(ModelError):
        await executor.execute(
            model=model,
            operation=operation,
            policy=_retry_policy(max_attempts=3),
        )

    assert request_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["jev-classifier", "openai", "subq", "jev-llm"])
@pytest.mark.parametrize("failure_kind", ["timeout", "network"])
async def test_public_provider_call_retries_typed_transport_causes(
    provider: str,
    failure_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_count = 0

    def fail_once(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if request_count == 1:
            if failure_kind == "timeout":
                raise httpx.ReadTimeout("provider timed out", request=request)
            raise httpx.ConnectError("provider connection failed", request=request)
        provider_name = provider.removesuffix("-classifier").removesuffix("-llm")
        return httpx.Response(200, json=_provider_response(provider_name))

    model, operation = _provider_call(provider, monkeypatch, fail_once)
    executor = RetryExecutor(
        sleep=lambda _: asyncio.sleep(0),
        uniform=lambda _lower, _upper: 0.0,
        monotonic=lambda: 0.0,
    )

    result = await executor.execute(
        model=model,
        operation=operation,
        policy=_retry_policy(max_attempts=2),
    )

    assert result is not None
    assert request_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["jev-classifier", "openai", "subq", "jev-llm"])
async def test_public_provider_call_fails_fast_for_unknown_request_error_cause(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_count = 0
    transport_errors: list[httpx.RequestError] = []

    def fail_with_unknown_cause(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        error = httpx.RequestError("unclassified transport failure", request=request)
        transport_errors.append(error)
        raise error

    model, operation = _provider_call(provider, monkeypatch, fail_with_unknown_cause)
    executor = RetryExecutor(
        sleep=lambda _: asyncio.sleep(0),
        uniform=lambda _lower, _upper: 0.0,
        monotonic=lambda: 0.0,
    )

    with pytest.raises(ModelError) as raised:
        await executor.execute(
            model=model,
            operation=operation,
            policy=_retry_policy(max_attempts=3),
        )

    assert request_count == 1
    assert raised.value.__cause__ is transport_errors[0]


@pytest.mark.asyncio
async def test_retry_deadline_propagates_latest_error_when_operation_crosses_deadline() -> None:
    model = BaseModel(provider="test", model_name="operation-deadline")
    clock = _Clock()
    failure = ModelRateLimitError("provider rejected request", provider_info=None)
    attempt_count = 0

    async def invoke() -> str:
        nonlocal attempt_count
        attempt_count += 1
        clock.value = 1.0
        raise failure

    async def unexpected_sleep(_: float) -> None:
        pytest.fail("an expired deadline must not sleep")

    with pytest.raises(ModelRateLimitError) as raised:
        await RetryExecutor(
            sleep=unexpected_sleep,
            uniform=lambda _lower, _upper: pytest.fail("expired deadline must not sample jitter"),
            monotonic=clock,
        ).execute(
            model=model,
            operation=invoke,
            policy=_retry_policy(max_attempts=3, timeout_sec=1.0),
        )

    assert raised.value is failure
    assert attempt_count == 1


@pytest.mark.asyncio
async def test_retry_deadline_cancels_inflight_operation_and_raises_provider_timeout() -> None:
    model = BaseModel(provider="test", model_name="inflight-deadline")
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def never_finishes() -> str:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
        return "unreachable"

    with pytest.raises(ModelTimeoutError) as raised:
        await asyncio.wait_for(
            RetryExecutor(
                sleep=lambda _: asyncio.sleep(0),
                uniform=lambda _lower, _upper: 0.0,
                monotonic=lambda: 0.0,
            ).execute(
                model=model,
                operation=never_finishes,
                policy=_retry_policy(max_attempts=3, timeout_sec=1.0),
            ),
            timeout=2.0,
        )

    assert raised.value.provider_info is model.provider_info
    assert started.is_set()
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_retry_deadline_skips_wait_that_would_reach_deadline() -> None:
    model = BaseModel(provider="test", model_name="wait-deadline")
    clock = _Clock()
    failure = ModelRateLimitError("provider rejected request", provider_info=None)
    attempt_count = 0
    sleep_calls: list[float] = []

    async def invoke() -> str:
        nonlocal attempt_count
        attempt_count += 1
        raise failure

    async def record_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    policy = RetryPolicy(
        max_attempts=3,
        backoff="exponential",
        base_delay_ms=1_000,
        max_delay_ms=1_000,
        retry_on=["rate_limit"],
        timeout_sec=1.0,
    )
    with pytest.raises(ModelRateLimitError) as raised:
        await RetryExecutor(
            sleep=record_sleep,
            uniform=lambda _lower, upper: upper,
            monotonic=clock,
        ).execute(model=model, operation=invoke, policy=policy)

    assert raised.value is failure
    assert attempt_count == 1
    assert sleep_calls == []


@pytest.mark.asyncio
async def test_retry_deadline_rechecks_after_sleep_overshoots() -> None:
    model = BaseModel(provider="test", model_name="sleep-overshoot")
    clock = _Clock()
    failure = ModelRateLimitError("provider rejected request", provider_info=None)
    attempt_count = 0
    delays: list[float] = []

    async def invoke() -> str:
        nonlocal attempt_count
        attempt_count += 1
        raise failure

    async def overshoot(delay: float) -> None:
        delays.append(delay)
        clock.value = 1.1

    with pytest.raises(ModelRateLimitError) as raised:
        await RetryExecutor(
            sleep=overshoot,
            uniform=lambda _lower, _upper: 0.25,
            monotonic=clock,
        ).execute(
            model=model,
            operation=invoke,
            policy=RetryPolicy(
                max_attempts=3,
                backoff="exponential",
                base_delay_ms=500,
                max_delay_ms=500,
                retry_on=["rate_limit"],
                timeout_sec=1.0,
            ),
        )

    assert raised.value is failure
    assert attempt_count == 1
    assert delays == [0.25]


@pytest.mark.asyncio
@pytest.mark.parametrize("finished_at", [1.0, 1.25], ids=["deadline-equality", "after-deadline"])
async def test_retry_deadline_rejects_success_observed_at_or_after_deadline(
    finished_at: float,
) -> None:
    model = BaseModel(provider="test", model_name="late-success")
    clock = _Clock()

    async def invoke() -> str:
        clock.value = finished_at
        return "late result"

    with pytest.raises(ModelTimeoutError):
        await RetryExecutor(
            sleep=lambda _: asyncio.sleep(0),
            uniform=lambda _lower, _upper: 0.0,
            monotonic=clock,
        ).execute(
            model=model,
            operation=invoke,
            policy=_retry_policy(max_attempts=1, timeout_sec=1.0),
        )


pytestmark = pytest.mark.ordinary

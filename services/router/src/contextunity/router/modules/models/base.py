"""Base interfaces for model providers (multimodal LLM + embeddings).
Hierarchy:
    BaseModel (identity, observability — model-type agnostic)
    ├── BaseLLM(BaseModel)  — text generation contract
    └── BaseEmbeddings(BaseModel) — vector embeddings contract
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import ClassVar, Protocol, runtime_checkable

from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
    validate_classification_result,
)

from .pricing import calculate_model_cost, get_model_price
from .streaming import ModelStream
from .types import (
    BillingMode,
    ClassifierResponse,
    ModelBudgetExceededError,
    ModelCapabilities,
    ModelCapability,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
    ModelType,
    ProviderInfo,
    TextPart,
)


def _request_output_bound(request: ModelRequest, provider: str) -> int | None:
    """Return the output-token limit selected by the current provider adapter."""
    if request.max_output_tokens is not None:
        return _positive_output_limit(request.max_output_tokens)
    provider_keys = (
        ("max_output_tokens", "max_tokens", "max_completion_tokens")
        if provider == "openai"
        else ("max_output_tokens", "max_tokens")
    )
    for key in provider_keys:
        value = request.provider_config.get(key)
        if value:
            return _positive_output_limit(value)
    return None


def _positive_output_limit(value: object) -> int:
    """Require a positive integer output limit supplied at a typed boundary."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ModelBudgetExceededError("Model output token bound is invalid")
    return value


def estimate_model_request_cost(
    model_key: str,
    provider: str,
    request: ModelRequest,
) -> int:
    """Estimate a provider-bound text request in integer USD micros.

    The estimate uses the model catalog's verified output limit unless the
    request carries a narrower limit that its provider adapter forwards.
    """
    if any(not isinstance(part, TextPart) for part in request.parts):
        raise ModelBudgetExceededError("Model request input cannot be budgeted")
    price_entry = get_model_price(model_key)
    if price_entry is None:
        raise ModelBudgetExceededError("Model price unavailable")
    explicit_output_limit = _request_output_bound(request, provider)
    has_output_price = any(rate.output_per_million > 0 for rate in price_entry.rates)
    api_output_limit = price_entry.max_output_tokens
    if has_output_price and api_output_limit is None:
        raise ModelBudgetExceededError("Model output token bound unavailable")
    if explicit_output_limit is not None and api_output_limit is not None:
        output_tokens = min(explicit_output_limit, api_output_limit)
    elif explicit_output_limit is not None:
        output_tokens = explicit_output_limit
    elif api_output_limit is not None:
        output_tokens = api_output_limit
    elif has_output_price:
        raise ModelBudgetExceededError("Model output token bound unavailable")
    else:
        output_tokens = 0

    # Current provider adapters do not forward service_tier, so standard is
    # the effective charged tier even when an ignored raw key is present.
    input_text = request.to_text_prompt(include_system=True)
    input_tokens = max(1, len(input_text.encode("utf-8")) + 32)
    estimate = calculate_model_cost(
        model_key,
        input_tokens,
        output_tokens,
        phase="preflight",
        service_tier="standard",
        cached_input_tokens=0,
    )
    if estimate is None:
        raise ModelBudgetExceededError("Model price unavailable for preflight")
    return math.ceil(estimate.total_cost * 1_000_000)


@runtime_checkable
class AsyncClosableModelStream(Protocol):
    """Async model stream that supports deterministic consumer-side closure."""

    async def aclose(self) -> None:
        """Close the stream and run its terminal cleanup."""
        ...


async def close_model_stream(stream: object) -> None:
    """Close an async model iterator when its concrete adapter supports it."""
    if isinstance(stream, AsyncClosableModelStream):
        await stream.aclose()


# ---------------------------------------------------------------------------
# BaseModel — type-agnostic model identity & observability
# ---------------------------------------------------------------------------


class BaseModel(ABC):
    """Type-agnostic model base class.

    Owns identity (``model_key``, ``provider_info``) and observability hooks.
    Does NOT define text-generation methods — those live in ``BaseLLM``.

    Subclasses must set ``model_type`` as a ClassVar.

    Construction contract::

        super().__init__(provider="openai", model_name="gpt-5.6-luna")

    After ``__init__``:
    - ``self._model_key`` = ``"openai/gpt-5.6-luna"``
    - ``self._model_name`` = ``"gpt-5.6-luna"``
    - ``self._provider_info`` = ``ProviderInfo(...)``
    """

    model_type: ClassVar[ModelType]
    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset()
    billing_mode: ClassVar[BillingMode] = "api"

    def __init__(self, *, provider: str, model_name: str) -> None:
        """Set identity: build ``_model_key`` and ``_provider_info`` from provider/model_name."""
        self._model_name: str = model_name
        self._model_key: str = f"{provider}/{model_name}"
        self._provider_info: ProviderInfo = ProviderInfo(
            provider=provider,
            model_name=model_name,
            model_key=self._model_key,
        )

    @property
    def model_key(self) -> str:
        """Provider-qualified model identifier (e.g. ``"openai/gpt-5.6-luna"``)."""
        return getattr(self, "_model_key", type(self).__name__)

    @property
    def provider_info(self) -> ProviderInfo:
        """Normalized provider information."""
        return self._provider_info

    @property
    def budget_model_key(self) -> str:
        """Return the price-table key used for Router budget preflight."""
        return self.model_key

    def estimate_output_tokens(self, request: ModelRequest) -> int:
        """Return the greatest output token count the provider can produce.

        Explicit request or provider limits take precedence when the current
        adapter forwards them. The verified catalog limit bounds every request.

        Raises:
            ModelBudgetExceededError: If a billed model lacks a verified output bound.
        """
        price_entry = get_model_price(self.budget_model_key)
        if price_entry is None:
            raise ModelBudgetExceededError("Model price unavailable")
        explicit_output_limit = _request_output_bound(request, self.provider_info.provider)
        has_output_price = any(rate.output_per_million > 0 for rate in price_entry.rates)
        api_output_limit = price_entry.max_output_tokens
        if has_output_price and api_output_limit is None:
            raise ModelBudgetExceededError("Model output token bound unavailable")
        if explicit_output_limit is not None and api_output_limit is not None:
            return min(explicit_output_limit, api_output_limit)
        if explicit_output_limit is not None:
            return explicit_output_limit
        if api_output_limit is not None:
            return api_output_limit
        if has_output_price:
            raise ModelBudgetExceededError("Model output token bound unavailable")
        return 0

    def estimate_cost(self, request: ModelRequest) -> int:
        """Estimate one request's cold-cache provider cost in integer USD micros.

        Text input uses a conservative UTF-8 byte bound. Billed language models
        require a request output limit or the provider's published API limit in
        the price catalog. Models with zero output pricing do not need an output
        token bound.

        Raises:
            ModelBudgetExceededError: If request modalities, pricing, tier, or
                billed output bounds cannot be estimated before provider I/O.
        """
        if self.billing_mode == "subscription":
            return 0
        return estimate_model_request_cost(
            self.budget_model_key,
            self.provider_info.provider,
            request,
        )

    # ── Retry infrastructure ──────────────────────────────────────────

    _RETRYABLE_TRIGGERS: ClassVar[set[str]] = {"network", "timeout", "rate_limit"}
    """Base-level retryable error triggers.  Subclasses extend this set."""

    def _is_retryable(self, error: Exception, policy: RetryPolicy) -> bool:
        """Return ``True`` if *error* maps to a trigger listed in *policy.retry_on*
        and the trigger is in this model class's ``_RETRYABLE_TRIGGERS`` set.
        """
        from .types import (
            ModelAuthenticationError,
            ModelBudgetExceededError,
            ModelCapabilityError,
            ModelQuotaExhaustedError,
            ModelResponseFormatError,
        )

        if isinstance(
            error,
            (
                ModelBudgetExceededError,
                ModelCapabilityError,
                ModelAuthenticationError,
                ModelQuotaExhaustedError,
                ModelResponseFormatError,
            ),
        ):
            return False

        trigger = self._error_to_trigger(error)
        if trigger is None:
            return False
        return trigger in policy.retry_on and trigger in self._RETRYABLE_TRIGGERS

    def is_retryable(self, error: Exception, policy: RetryPolicy) -> bool:
        """Expose retry eligibility to Router-owned invocation orchestration."""
        return self._is_retryable(error, policy)

    @staticmethod
    def _error_to_trigger(error: Exception) -> str | None:
        """Map a runtime exception to a retry trigger key."""
        # Import locally to avoid circular deps — these types live in
        # the same package but may import BaseModel themselves.
        import httpx

        from .types import ModelRateLimitError, ModelTimeoutError

        if isinstance(error, (ModelTimeoutError, httpx.TimeoutException, TimeoutError)):
            return "timeout"
        if isinstance(error, ModelRateLimitError):
            return "rate_limit"
        status_code = BaseModel._provider_status_code(error)
        if status_code is not None:
            if status_code == 429:
                return "rate_limit"
            if 500 <= status_code < 600:
                return "network"
            return None
        if isinstance(error, httpx.NetworkError):
            return "network"
        if isinstance(error, (ConnectionError, OSError)):
            return "network"

        cause = error.__cause__
        visited_causes: set[int] = set()
        while cause is not None and id(cause) not in visited_causes:
            visited_causes.add(id(cause))
            if isinstance(cause, httpx.TimeoutException):
                return "timeout"
            if isinstance(cause, httpx.NetworkError):
                return "network"
            status_code = BaseModel._provider_status_code(cause)
            if status_code is not None:
                if status_code == 429:
                    return "rate_limit"
                if 500 <= status_code < 600:
                    return "network"
            cause = cause.__cause__
        return None

    @staticmethod
    def _provider_status_code(error: BaseException) -> int | None:
        """Return an HTTP status from the transport or OpenAI-compatible SDK."""
        import httpx

        if isinstance(error, httpx.HTTPStatusError):
            return error.response.status_code
        try:
            from openai import APIStatusError
        except ImportError:
            return None
        if isinstance(error, APIStatusError):
            return error.status_code
        return None

    def _normalize_provider_error(self, error: Exception) -> Exception:
        """Normalize HTTP authentication and server failures, retaining their cause."""
        from .types import ModelAuthenticationError, ModelError, ModelRateLimitError

        status_code = self._provider_status_code(error)
        if status_code is None:
            return error
        if status_code in {401, 403}:
            normalized_auth = ModelAuthenticationError(
                "Model provider rejected credentials", provider_info=self._provider_info
            )
            normalized_auth.__cause__ = error
            return normalized_auth
        if status_code == 429:
            normalized_rate_limit = ModelRateLimitError(
                "Model provider rate limit reached", provider_info=self._provider_info
            )
            normalized_rate_limit.__cause__ = error
            return normalized_rate_limit
        if not 500 <= status_code < 600:
            if 400 <= status_code < 500:
                normalized = ModelError(
                    "Model provider rejected the request",
                    provider_info=self._provider_info,
                )
                normalized.__cause__ = error
                return normalized
            return error

        normalized = ModelError(
            "Model provider returned an HTTP server error",
            provider_info=self._provider_info,
        )
        normalized.__cause__ = error
        return normalized

    @staticmethod
    def _compute_retry_delay(policy: RetryPolicy, attempt: int) -> float:
        """Compute delay in seconds for the given zero-based *attempt*.

        ``"fixed"`` returns ``base_delay_ms`` every time; ``"exponential"``
        doubles per attempt and caps at ``max_delay_ms``.
        """
        if policy.backoff == "none":
            return 0.0
        base = policy.base_delay_ms / 1000.0
        if policy.backoff == "fixed":
            return base
        # exponential: base * 2^attempt, capped at max_delay_ms
        multiplier = 1.0
        for _ in range(attempt):
            multiplier *= 2.0
        max_delay_sec = float(policy.max_delay_ms) / 1000.0
        return min(base * multiplier, max_delay_sec)

    @staticmethod
    def compute_retry_delay(policy: RetryPolicy, attempt: int) -> float:
        """Expose the policy-derived delay to Router-owned retry orchestration."""
        return BaseLLM._compute_retry_delay(policy, attempt)


# ---------------------------------------------------------------------------
# BaseLLM — text-generation contract
# ---------------------------------------------------------------------------


class BaseLLM(BaseModel, ABC):
    """Multimodal LLM interface.

    Brain events (``llm_start`` / ``llm_end``) are emitted automatically
    by ``generate()`` and ``stream()``.  Cost estimation is applied
    automatically after every generation if ``total_cost`` is absent.

    Router runtime callers route every invocation through
    ``ModelInvocationGateway``. The gateway owns retry policy, provider-attempt
    telemetry, and fallback lineage; it invokes this compatibility method with
    a single-attempt policy. ``generate()`` retains its retry loop only for
    non-Router provider compatibility callers.

    Providers must implement:
    - ``_generate()`` async method
    - ``_stream()`` async generator

    Optionally override:
    - ``capabilities`` property for multimodal support declaration
    - ``get_token_count()`` if a real tokenizer is available
    - ``generate_batch()`` for optimized batch processing
    """

    model_type: ClassVar[ModelType] = ModelType.LLM
    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset(
        {ModelCapability.TEXT_GENERATION}
    )

    _default_capabilities: ClassVar[ModelCapabilities] = ModelCapabilities(supports_text=True)
    _RETRYABLE_TRIGGERS: ClassVar[set[str]] = {
        "network",
        "timeout",
        "rate_limit",
    }

    _logger: ClassVar[logging.Logger] = logging.getLogger("contextunity.router.models")

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare what modalities this model supports."""
        return getattr(self, "_capabilities", self._default_capabilities)

    @abstractmethod
    async def _generate(
        self,
        request: ModelRequest,
    ) -> ModelResponse:
        """Provider-specific single-shot generation.

        Called by ``generate()`` inside the retry loop.  Must translate
        ``request.parts`` into the provider's native API call and return a
        populated ``ModelResponse`` with at minimum ``.text`` and ``.usage``.
        """
        raise NotImplementedError

    @abstractmethod
    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Provider-specific streaming generation.

        Yields ``TextDelta`` events for incremental text, followed by a
        ``UsageEvent`` when the stream completes.  Called directly by
        ``stream()`` which auto-enriches cost data on the final event.
        """
        raise NotImplementedError

    async def generate(
        self,
        request: ModelRequest,
        *,
        retry_policy: RetryPolicy | None = None,
        **kwargs: object,
    ) -> ModelResponse:
        """Generate a response with automatic retry."""
        import asyncio

        policy = retry_policy or RetryPolicy()
        start = time.monotonic()
        last_error: Exception | None = None

        for attempt in range(policy.max_attempts):
            try:
                response = await self._generate(request, **kwargs)

                # Auto-enrich cost if the provider didn't set it
                if response.usage and response.usage.total_cost is None:
                    _ = response.usage.estimate_cost(self._model_name)

                # Validate response format
                self._validate_response_format(request, response)

                return response

            except Exception as caught_error:
                error = self._normalize_provider_error(caught_error)
                last_error = error

                # Check if this error qualifies for retry
                if not self._is_retryable(error, policy):
                    if error is caught_error:
                        raise
                    raise error from caught_error

                # Check if we've exhausted attempts
                if attempt >= policy.max_attempts - 1:
                    if error is caught_error:
                        raise
                    raise error from caught_error

                # Check time budget
                elapsed = time.monotonic() - start
                if elapsed >= policy.timeout_sec:
                    self._logger.warning(
                        "Retry budget exhausted for %s after %.1fs (%d attempts)",
                        self.model_key,
                        elapsed,
                        attempt + 1,
                    )
                    if error is caught_error:
                        raise
                    raise error from caught_error

                delay = self._compute_retry_delay(policy, attempt)
                self._logger.info(
                    "Retrying %s (attempt %d/%d) after %s in %.1fs",
                    self.model_key,
                    attempt + 2,
                    policy.max_attempts,
                    type(error).__name__,
                    delay,
                )
                if delay > 0:
                    await asyncio.sleep(delay)

        # Should not reach here, but just in case
        assert last_error is not None  # noqa: S101
        raise last_error

    def stream(
        self,
        request: ModelRequest,
    ) -> ModelStream:
        """Return a lazy stream that owns response assembly and adapter cleanup."""
        return ModelStream(
            lambda: self._stream(request),
            close_model_stream,
            model_name=self._model_name,
            provider_info=self._provider_info,
        )

    async def generate_batch(
        self,
        requests: list[ModelRequest],
    ) -> list[ModelResponse]:
        """Generate responses for multiple requests."""
        import asyncio

        results = await asyncio.gather(
            *[self._generate(req) for req in requests],
            return_exceptions=True,
        )
        responses: list[ModelResponse] = []
        for result in results:
            if isinstance(result, BaseException):
                raise result
            responses.append(result)
        return responses

    def get_token_count(self, text: str) -> int:
        """Count tokens in text."""
        if not text:
            return 0
        return max(1, len(text.split()))

    @staticmethod
    def _validate_response_format(request: ModelRequest, response: ModelResponse) -> None:
        """Validate that the response matches the requested format."""
        fmt = request.response_format
        if fmt is None or fmt == "text":
            return

        if fmt == "json_object":
            text = response.text.strip()
            try:
                _ = json_loads(text)
            except ValueError as exc:
                raise ModelResponseFormatError(
                    "Model returned invalid JSON for response_format=json_object",
                    provider_info=response.raw_provider,
                ) from exc


# ---------------------------------------------------------------------------
# BaseClassifier — native decision contract
# ---------------------------------------------------------------------------


def validate_classifier_result(
    request: ClassificationRequest,
    result: ClassificationResult,
) -> ClassificationResult:
    """Apply the shared option-space and confidence-threshold rules."""
    try:
        validate_classification_result(result, request)
    except ValueError:
        return ClassificationResult(
            status="uncertain",
            selected_option_id=None,
            reason_code="invalid_candidate_id",
            confidence=result.confidence,
            margin=result.margin,
        )
    if (
        request.threshold is not None
        and result.status == "selected"
        and (result.confidence is None or result.confidence < request.threshold)
    ):
        return ClassificationResult(
            status="uncertain",
            selected_option_id=None,
            reason_code="uncertain",
            confidence=result.confidence,
            margin=result.margin,
        )
    return result


class BaseClassifier(BaseModel, ABC):
    """Non-autoregressive classifier contract for typed option requests.

    Providers receive the canonical request and return the canonical result.
    The base class applies Router-side result validation and retry policy.
    """

    model_type: ClassVar[ModelType] = ModelType.CLASSIFIER
    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset(
        {ModelCapability.CLASSIFICATION}
    )
    _RETRYABLE_TRIGGERS: ClassVar[set[str]] = {
        "network",
        "timeout",
        "rate_limit",
    }

    @abstractmethod
    async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
        """Return one closed result for the supplied candidate option set."""

    async def _classify_with_usage(self, request: ClassificationRequest) -> ClassifierResponse:
        """Return a result and any token usage reported by the provider."""
        return ClassifierResponse(result=await self._classify(request))

    async def classify_with_usage(
        self,
        request: ClassificationRequest,
        *,
        retry_policy: RetryPolicy | None = None,
    ) -> ClassifierResponse:
        """Classify a typed request and preserve provider-reported token usage."""
        if not request.options:
            return ClassifierResponse(
                result=ClassificationResult(
                    status="no_match",
                    selected_option_id=None,
                    reason_code="no_match",
                )
            )

        policy = retry_policy or RetryPolicy()
        started_at = time.monotonic()
        for attempt in range(policy.max_attempts):
            try:
                response = await self._classify_with_usage(request)
                validated = validate_classifier_result(request, response.result)
                return ClassifierResponse(result=validated, usage=response.usage)
            except Exception as caught_error:
                error = self._normalize_provider_error(caught_error)
                retryable = self.is_retryable(error, policy)
                exhausted = attempt >= policy.max_attempts - 1
                timed_out = time.monotonic() - started_at >= policy.timeout_sec
                if not retryable or exhausted or timed_out:
                    if error is caught_error:
                        raise
                    raise error from caught_error
                delay = self.compute_retry_delay(policy, attempt)
                if delay > 0:
                    await asyncio.sleep(delay)

        raise RuntimeError("Classifier retry loop ended unexpectedly")

    async def classify(
        self,
        request: ClassificationRequest,
        *,
        retry_policy: RetryPolicy | None = None,
    ) -> ClassificationResult:
        """Classify a typed request with Router-owned retry and result validation."""
        return (await self.classify_with_usage(request, retry_policy=retry_policy)).result


# ---------------------------------------------------------------------------
# BaseEmbeddings — vectorization contract
# ---------------------------------------------------------------------------


class BaseEmbeddings(BaseModel, ABC):
    """Vectorization model interface."""

    model_type: ClassVar[ModelType] = ModelType.EMBEDDINGS
    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset(
        {ModelCapability.EMBEDDING}
    )

    @abstractmethod
    async def embed_query(self, text: str) -> list[float]:
        """Return a dense embedding vector for a single query string."""
        raise NotImplementedError

    @abstractmethod
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Return embedding vectors for a batch of document strings."""
        raise NotImplementedError


__all__ = [
    "AsyncClosableModelStream",
    "BaseEmbeddings",
    "BaseClassifier",
    "BaseLLM",
    "BaseModel",
    "close_model_stream",
    "validate_classifier_result",
]

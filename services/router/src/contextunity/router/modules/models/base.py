"""Base interfaces for model providers (multimodal LLM + embeddings).

Hierarchy:
    BaseModel (identity, observability — model-type agnostic)
    ├── BaseLLM(BaseModel)  — text generation contract
    └── BaseEmbeddings(BaseModel) — vector embeddings contract
"""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, AsyncIterator, ClassVar

from contextunity.core.manifest.router import RetryPolicy

from contextunity.router.cortex.events import BrainEventType

from .types import (
    ModelCapabilities,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
    ModelType,
    ProviderInfo,
    ResponseFormat,
    UsageEvent,
    UsageStats,
)

if TYPE_CHECKING:
    from contextunity.core.tokens import ContextToken


def _emit_brain_event(event_type: BrainEventType, model_key: str, data: dict[str, object]) -> None:
    """Emit a BrainEvent; silently swallow if no callback manager is active."""
    try:
        from langchain_core.callbacks import dispatch_custom_event

        from contextunity.router.cortex.events import BrainEvent

        dispatch_custom_event(
            "brain_event",
            {"event": BrainEvent(type=event_type, node=model_key, data=data)},
        )
    except RuntimeError:
        # No callback manager context (e.g. unit tests, CLI tools)
        pass


def _emit_usage_event(model_key: str, usage: UsageStats | None) -> None:
    """Emit an ``llm_end`` brain event with token usage data."""
    data: dict[str, object] = {"model": model_key}
    if usage:
        data["input_tokens"] = usage.input_tokens or 0
        data["output_tokens"] = usage.output_tokens or 0
        data["total_cost"] = usage.total_cost or 0.0
    _emit_brain_event("llm_end", model_key, data)


# ---------------------------------------------------------------------------
# BaseModel — type-agnostic model identity & observability
# ---------------------------------------------------------------------------


class BaseModel(ABC):
    """Type-agnostic model base class.

    Owns identity (``model_key``, ``provider_info``) and observability hooks.
    Does NOT define text-generation methods — those live in ``BaseLLM``.

    Subclasses must set ``model_type`` as a ClassVar.

    Construction contract::

        super().__init__(provider="openai", model_name="gpt-5-mini")

    After ``__init__``:
    - ``self._model_key`` = ``"openai/gpt-5-mini"``
    - ``self._model_name`` = ``"gpt-5-mini"``
    - ``self._provider_info`` = ``ProviderInfo(...)``
    """

    model_type: ClassVar[ModelType]

    def __init__(self, *, provider: str, model_name: str) -> None:
        self._model_name = model_name
        self._model_key = f"{provider}/{model_name}"
        self._provider_info = ProviderInfo(
            provider=provider,
            model_name=model_name,
            model_key=self._model_key,
        )

    @property
    def model_key(self) -> str:
        """Provider-qualified model identifier (e.g. ``"openai/gpt-5.1"``)."""
        return getattr(self, "_model_key", type(self).__name__)

    @property
    def provider_info(self) -> ProviderInfo:
        """Normalized provider information."""
        return self._provider_info

    # ── Retry infrastructure ──────────────────────────────────────────

    _RETRYABLE_TRIGGERS: ClassVar[set[str]] = {"network", "timeout"}
    """Base-level retryable error triggers.  Subclasses extend this set."""

    def _is_retryable(self, error: Exception, policy: RetryPolicy) -> bool:
        """Check if *error* qualifies for retry under *policy*.

        Returns ``True`` if the error maps to a trigger listed in
        ``policy.retry_on`` **and** that trigger is recognised by this
        model type (``_RETRYABLE_TRIGGERS``).
        """
        trigger = self._error_to_trigger(error)
        if trigger is None:
            return False
        return trigger in policy.retry_on and trigger in self._RETRYABLE_TRIGGERS

    @staticmethod
    def _error_to_trigger(error: Exception) -> str | None:
        """Map a runtime exception to a retry trigger key."""
        # Import locally to avoid circular deps — these types live in
        # the same package but may import BaseModel themselves.
        from .types import (
            ModelRateLimitError,
            ModelResponseFormatError,
            ModelTimeoutError,
        )

        if isinstance(error, ModelTimeoutError):
            return "timeout"
        if isinstance(error, ModelRateLimitError):
            return "rate_limit"
        if isinstance(error, ModelResponseFormatError):
            return "response_format"
        if isinstance(error, (ConnectionError, OSError)):
            return "network"
        return None

    @staticmethod
    def _compute_retry_delay(policy: RetryPolicy, attempt: int) -> float:
        """Compute delay in seconds for the given zero-based *attempt*."""
        if policy.backoff == "none":
            return 0.0
        base = policy.base_delay_ms / 1000.0
        if policy.backoff == "fixed":
            return base
        # exponential: base * 2^attempt, capped at max_delay_ms
        delay = base * (2**attempt)
        return min(delay, policy.max_delay_ms / 1000.0)


# ---------------------------------------------------------------------------
# BaseLLM — text-generation contract
# ---------------------------------------------------------------------------


class BaseLLM(BaseModel):
    """Multimodal LLM interface.

    Brain events (``llm_start`` / ``llm_end``) are emitted automatically
    by ``generate()`` and ``stream()``.  Cost estimation is applied
    automatically after every generation if ``total_cost`` is absent.

    Retry loop lives in ``generate()`` — controlled by ``RetryPolicy``.
    When all retry attempts are exhausted the last error propagates to
    ``FallbackModel`` which tries the next candidate.

    Providers must implement:
    - ``_generate()`` async method
    - ``_stream()`` async generator

    Optionally override:
    - ``capabilities`` property for multimodal support declaration
    - ``get_token_count()`` if a real tokenizer is available
    - ``generate_batch()`` for optimized batch processing
    """

    model_type: ClassVar[ModelType] = ModelType.LLM

    _default_capabilities: ClassVar[ModelCapabilities] = ModelCapabilities(supports_text=True)
    _RETRYABLE_TRIGGERS: ClassVar[set[str]] = {
        "network",
        "timeout",
        "rate_limit",
        "response_format",
    }

    _logger: ClassVar[logging.Logger] = logging.getLogger("contextunity.router.models")

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare what modalities this model supports.

        Text-only providers inherit the default.  Multimodal providers
        set ``self._capabilities`` in ``__init__``.
        """
        return getattr(self, "_capabilities", self._default_capabilities)

    @abstractmethod
    async def _generate(
        self,
        request: ModelRequest,
    ) -> ModelResponse:
        """Generate a response from the model (provider implementation)."""
        raise NotImplementedError

    @abstractmethod
    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream tokens from the model (provider implementation)."""
        raise NotImplementedError

    async def generate(
        self,
        request: ModelRequest,
        *,
        token: ContextToken | None = None,
        retry_policy: RetryPolicy | None = None,
        **kwargs: object,
    ) -> ModelResponse:
        """Generate a response with automatic retry.

        Emits ``llm_start`` / ``llm_end`` brain events automatically.
        Applies cost estimation, response-format validation, and
        retries according to *retry_policy*.

        Cost budget (``budget_usd``) is enforced at the ``FallbackModel``
        level — it tracks cumulative cost across ALL candidates
        (primary + fallbacks + retries) and stops generation completely
        when exceeded.
        """
        import asyncio

        policy = retry_policy or RetryPolicy()
        start = time.monotonic()
        last_error: Exception | None = None

        for attempt in range(policy.max_attempts):
            try:
                _emit_brain_event("llm_start", self.model_key, {})
                response = await self._generate(request, **kwargs)

                # Auto-enrich cost if the provider didn't set it
                if response.usage and response.usage.total_cost is None:
                    response.usage.estimate_cost(self._model_name)

                # Auto-attach ProviderInfo if provider omitted it
                if response.raw_provider is None:  # type: ignore[comparison-overlap]
                    response = response.model_copy(update={"raw_provider": self._provider_info})

                # Validate response format
                self._validate_response_format(request, response)

                _emit_usage_event(self.model_key, response.usage)
                return response

            except Exception as e:
                last_error = e

                # Check if this error qualifies for retry
                if not self._is_retryable(e, policy):
                    raise

                # Check if we've exhausted attempts
                if attempt >= policy.max_attempts - 1:
                    raise

                # Check time budget
                elapsed = time.monotonic() - start
                if elapsed >= policy.timeout_sec:
                    self._logger.warning(
                        "Retry budget exhausted for %s after %.1fs (%d attempts)",
                        self.model_key,
                        elapsed,
                        attempt + 1,
                    )
                    raise

                delay = self._compute_retry_delay(policy, attempt)
                self._logger.info(
                    "Retrying %s (attempt %d/%d) after %s in %.1fs",
                    self.model_key,
                    attempt + 2,
                    policy.max_attempts,
                    type(e).__name__,
                    delay,
                )
                if delay > 0:
                    await asyncio.sleep(delay)

        # Should not reach here, but just in case
        assert last_error is not None  # noqa: S101
        raise last_error

    async def stream(
        self,
        request: ModelRequest,
        *,
        token: ContextToken | None = None,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream tokens. Token auto-resolved from context if omitted.

        Emits ``llm_start`` brain event before streaming, and ``llm_end``
        after the stream completes (capturing the ``UsageEvent`` if yielded).
        """
        _emit_brain_event("llm_start", self.model_key, {})
        usage_stats: UsageStats | None = None
        async for event in self._stream(request):
            if isinstance(event, UsageEvent):
                usage_stats = event.usage
                # Auto-enrich cost for stream too
                if usage_stats and usage_stats.total_cost is None:
                    usage_stats.estimate_cost(self._model_name)
            yield event
        _emit_usage_event(self.model_key, usage_stats)

    async def generate_batch(
        self,
        requests: list[ModelRequest],
        *,
        token: ContextToken | None = None,
    ) -> list[ModelResponse]:
        """Generate responses for multiple requests.

        Default implementation uses asyncio.gather for parallel execution.
        Providers with native batch APIs (e.g., Gemini) can override for efficiency.

        Note: This is still real-time generation, not async batch jobs.
        For async batch processing (e.g., OpenAI Batch API), use separate methods.
        """
        import asyncio

        results = await asyncio.gather(
            *[self._generate(req) for req in requests],
            return_exceptions=True,
        )
        responses = []
        for result in results:
            if isinstance(result, Exception):
                raise result
            responses.append(result)
        return responses

    def get_token_count(self, text: str) -> int:
        """Count tokens in text.

        Default implementation uses word splitting as a rough approximation.
        Override this method if the provider has access to a real tokenizer.
        """
        if not text:
            return 0
        return max(1, len(text.split()))

    @staticmethod
    def _validate_response_format(request: ModelRequest, response: ModelResponse) -> None:
        """Validate that the response matches the requested format.

        Raises ``ModelResponseFormatError`` if ``json_object`` was requested
        but the output is not valid JSON.  This error extends ``ModelError``,
        so ``FallbackModel`` catches it and tries the next candidate.
        """
        fmt = request.response_format
        if fmt is None or fmt == ResponseFormat.TEXT or fmt == "text":
            return

        if fmt == ResponseFormat.JSON_OBJECT or fmt == "json_object":
            text = response.text.strip()
            try:
                json.loads(text)
            except (json.JSONDecodeError, ValueError) as exc:
                raise ModelResponseFormatError(
                    f"Model returned invalid JSON for response_format=json_object: "
                    f"{exc!s}. Response text (first 200 chars): {text[:200]!r}",
                    provider_info=response.raw_provider,
                ) from exc


# ---------------------------------------------------------------------------
# BaseEmbeddings — vectorization contract
# ---------------------------------------------------------------------------


class BaseEmbeddings(BaseModel):
    """Vectorization model interface."""

    model_type: ClassVar[ModelType] = ModelType.EMBEDDINGS

    @abstractmethod
    async def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError

    @abstractmethod
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


__all__ = ["BaseModel", "BaseLLM", "BaseEmbeddings"]

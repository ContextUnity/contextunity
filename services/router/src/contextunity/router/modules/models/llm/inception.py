"""Inception Labs LLM provider (OpenAI-compatible API).
Mercury-2 is a diffusion-based language model from Inception Labs.
It is fully OpenAI-compatible at the HTTP level.
Docs: https://docs.inceptionlabs.ai/get-started/models
"""

from __future__ import annotations

from typing import Any, AsyncIterator

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.core import RouterConfig

from ..base import BaseLLM as BaseModel
from ..registry import model_registry
from ..types import (
    FinalTextEvent,
    ModelCapabilities,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextDeltaEvent,
    UsageStats,
)
from .openai_compat import build_native_openai_messages
from .types import InceptionProviderConfig, parse_reasoning_effort

logger = get_contextunit_logger(__name__)


@model_registry.register_llm("inception", "*")
class InceptionLLM(BaseModel):
    """Inception Labs provider (OpenAI-compatible).

    Mercury-2 features:
    - 128k token context window (max 50k output tokens)
    - Diffusion-based generation (not autoregressive)
    - Tool use / function calling support
    - Structured outputs via response_format
    - Reasoning effort control: instant, low, medium, high
    - Temperature range: 0.5 – 1.0 (default 0.75)
    """

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
    ) -> None:
        """Create an ``AsyncOpenAI`` client targeting the Inception Labs diffusion-model endpoint."""
        try:
            from openai import AsyncOpenAI
        except ImportError as e:
            raise ConfigurationError(
                "InceptionLLM requires `openai` package. Install with `pip install openai`."
            ) from e

        resolved_name = (model_name or "").strip() or "mercury-2"
        super().__init__(provider="inception", model_name=resolved_name)
        self._cfg = config

        # Support kwargs overrides (e.g. from ContextUnit metadata/payload)
        kw_api_key = kwargs.pop("api_key", None)
        kw_base_url = kwargs.pop("base_url", None)
        kw_base_url_str = kw_base_url if isinstance(kw_base_url, str) else None

        self._base_url = (
            kw_base_url_str or config.inception.base_url or "https://api.inceptionlabs.ai/v1"
        ).strip()

        # If project passed an API key via ContextUnit, use it instead of router env
        final_api_key = (
            kw_api_key if isinstance(kw_api_key, str) else (config.inception.api_key or None)
        )

        self._client = AsyncOpenAI(
            api_key=final_api_key,
            base_url=self._base_url,
            max_retries=config.llm.max_retries,
        )
        if kwargs:
            logger.debug("Ignoring unsupported InceptionLLM kwargs: %s", sorted(kwargs.keys()))

        self._capabilities = ModelCapabilities(
            supports_text=True, supports_image=False, supports_audio=False
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare modality support for the Inception backend."""
        return self._capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Call the OpenAI-compatible Inception endpoint and return a complete response."""
        from ..types import ModelQuotaExhaustedError, ModelRateLimitError

        messages = build_native_openai_messages(request)

        pc = InceptionProviderConfig(**request.provider_config)
        _temp = pc.temperature if pc.temperature is not None else None
        _max_tok = pc.get_max_tokens() or None

        # Pass reasoning_effort from config only if valid for OpenAI-compatible API.
        reasoning_effort = parse_reasoning_effort(self._cfg.inception.reasoning_effort)
        _kwargs: dict[str, Any] = {}
        if pc.response_format == "json_object":
            _kwargs["response_format"] = {"type": "json_object"}
        if reasoning_effort is not None:
            _kwargs["reasoning_effort"] = reasoning_effort

        provider_info = ProviderInfo(
            provider="inception",
            model_name=self._model_name,
            model_key=f"inception/{self._model_name}",
        )

        try:
            response = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                temperature=_temp,
                max_tokens=_max_tok,
                **_kwargs,
            )
        except Exception as e:
            try:
                from openai import AuthenticationError, RateLimitError
            except ImportError:
                raise e

            if isinstance(e, RateLimitError):
                raise ModelRateLimitError(
                    "Inception API rate limit exceeded", provider_info=provider_info
                ) from e
            if isinstance(e, AuthenticationError):
                raise ModelQuotaExhaustedError(
                    "Inception API authentication failed", provider_info=provider_info
                ) from e
            raise

        choice = response.choices[0]
        text = str(choice.message.content or "")

        usage_val = None
        if hasattr(response, "usage") and response.usage:
            usage_val = UsageStats(
                input_tokens=getattr(response.usage, "prompt_tokens", 0),
                output_tokens=getattr(response.usage, "completion_tokens", 0),
                total_tokens=getattr(response.usage, "total_tokens", 0),
            ).estimate_cost(self._model_name)

        return ModelResponse(
            text=text,
            usage=usage_val,
            raw_provider=provider_info,
        )

    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream token deltas from the OpenAI-compatible Inception endpoint."""
        pc = InceptionProviderConfig(**request.provider_config)
        messages = build_native_openai_messages(request)

        _temp = pc.temperature if pc.temperature is not None else None
        _max_tok = pc.get_max_tokens() or None
        reasoning_effort = parse_reasoning_effort(self._cfg.inception.reasoning_effort)

        async def _event_stream() -> AsyncIterator[ModelStreamEvent]:
            """Yield ``TextDelta`` / ``UsageEvent`` from the OpenAI-compatible Inception endpoint stream."""
            full = ""
            stream = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                stream=True,
                temperature=_temp,
                max_tokens=_max_tok,
                reasoning_effort=reasoning_effort,
            )
            async for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        full += delta
                        yield TextDeltaEvent(delta=delta)

            yield FinalTextEvent(text=full)

        return _event_stream()


__all__ = ["InceptionLLM"]

"""OpenRouter LLM provider (OpenAI-compatible API).
OpenRouter is an aggregator that provides access to hundreds of models
via a single OpenAI-compatible API.
"""

from __future__ import annotations

from typing import AsyncIterator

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
)
from .openai_compat import build_native_openai_messages
from .types import OpenRouterProviderConfig

logger = get_contextunit_logger(__name__)


@model_registry.register_llm("openrouter", "*")
class OpenRouterLLM(BaseModel):
    """OpenRouter provider (OpenAI-compatible).

    Supports text and images; actual capabilities depend on the underlying model.
    """

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
    ) -> None:
        """Create an ``AsyncOpenAI`` client targeting the OpenRouter multi-model gateway."""
        try:
            from openai import AsyncOpenAI
        except ImportError as e:
            raise ConfigurationError(
                "OpenRouterLLM requires `openai` package. Install with `pip install openai`."
            ) from e

        resolved_name = (model_name or "").strip() or "openai/gpt-5.1"
        super().__init__(provider="openrouter", model_name=resolved_name)
        self._cfg = config
        self._base_url = (
            config.openrouter.base_url or ""
        ).strip() or "https://openrouter.ai/api/v1"

        self._client = AsyncOpenAI(
            api_key=(config.openrouter.api_key or "skip"),
            base_url=self._base_url,
            max_retries=config.llm.max_retries,
        )
        if kwargs:
            logger.debug("Ignoring unsupported OpenRouterLLM kwargs: %s", sorted(kwargs.keys()))

        self._capabilities = ModelCapabilities(
            supports_text=True, supports_image=True, supports_audio=False
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare modality support for the OpenRouter backend."""
        return self._capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Call the OpenAI-compatible OpenRouter endpoint and return a complete response."""
        messages = build_native_openai_messages(request)
        pc = OpenRouterProviderConfig(**request.provider_config)
        _temp = pc.temperature if pc.temperature is not None else None
        _max_tok = pc.get_max_tokens() or None
        if pc.response_format == "json_object":
            response = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                temperature=_temp,
                max_tokens=_max_tok,
                response_format={"type": "json_object"},
            )
        else:
            response = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                temperature=_temp,
                max_tokens=_max_tok,
            )
        choice = response.choices[0]
        text = str(choice.message.content or "")

        return ModelResponse(
            text=text,
            raw_provider=ProviderInfo(
                provider="openrouter",
                model_name=self._model_name,
                model_key=f"openrouter/{self._model_name}",
            ),
        )

    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream token deltas from the OpenAI-compatible OpenRouter endpoint."""
        pc = OpenRouterProviderConfig(**request.provider_config)
        messages = build_native_openai_messages(request)

        async def _event_stream() -> AsyncIterator[ModelStreamEvent]:
            """Yield ``TextDelta`` / ``UsageEvent`` from the OpenAI-compatible OpenRouter endpoint stream."""
            full = ""
            stream = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                stream=True,
                temperature=pc.temperature if pc.temperature is not None else None,
                max_tokens=pc.get_max_tokens() or None,
            )
            async for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        full += delta
                        yield TextDeltaEvent(delta=delta)
            yield FinalTextEvent(text=full)

        return _event_stream()


__all__ = ["OpenRouterLLM"]

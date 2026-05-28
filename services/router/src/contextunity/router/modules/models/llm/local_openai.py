"""Local OpenAI-compatible LLM provider (vLLM/Ollama/etc).
This uses `openai` AsyncOpenAI with a custom base_url to connect
to locally-running OpenAI-compatible servers.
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
from .types import LocalProviderConfig

logger = get_contextunit_logger(__name__)


class _BaseLocalOpenAI(BaseModel):
    """Base class for local OpenAI-compatible providers."""

    def __init__(
        self,
        config: RouterConfig,
        *,
        provider: str,
        base_url: str,
        model_name: str | None = None,
        api_key: object | None = None,
        **kwargs: object,
    ) -> None:
        """Create an ``AsyncOpenAI`` client pointing at the given local *base_url*."""
        try:
            from openai import AsyncOpenAI
        except ImportError as e:
            raise ConfigurationError(
                "Local OpenAI-compatible providers require `openai` package."
            ) from e

        self._provider = provider
        resolved_name = (model_name or "").strip() or "llama3.1"
        super().__init__(provider=provider, model_name=resolved_name)
        self._base_url = base_url.strip()

        api_key_value = api_key if isinstance(api_key, str) and api_key else "local-key"
        self._client = AsyncOpenAI(
            base_url=self._base_url,
            api_key=api_key_value,
            max_retries=config.llm.max_retries,
        )
        if kwargs:
            logger.debug("Ignoring unsupported local provider kwargs: %s", sorted(kwargs.keys()))

        # Local servers support images for vision models; audio requires separate endpoint.
        self._capabilities = ModelCapabilities(
            supports_text=True, supports_image=True, supports_audio=False
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare modality support for the local OpenAI-compatible backend."""
        return self._capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Call the local vLLM/Ollama endpoint and return a complete response."""
        messages = build_native_openai_messages(request)
        pc = LocalProviderConfig(**request.provider_config)
        response = await self._client.chat.completions.create(
            model=self._model_name,
            messages=messages,
            timeout=request.timeout_sec,
            temperature=pc.temperature if pc.temperature is not None else None,
            max_tokens=pc.get_max_tokens() or None,
        )
        choice = response.choices[0]
        text = str(choice.message.content or "")

        return ModelResponse(
            text=text,
            raw_provider=ProviderInfo(
                provider=self._provider,
                model_name=self._model_name,
                model_key=f"{self._provider}/{self._model_name}",
            ),
        )

    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream token deltas from the local vLLM/Ollama endpoint."""
        messages = build_native_openai_messages(request)

        async def _event_stream() -> AsyncIterator[ModelStreamEvent]:
            """Yield ``TextDelta`` / ``UsageEvent`` from the local vLLM/Ollama endpoint stream."""
            full = ""
            _pc = LocalProviderConfig(**request.provider_config)
            stream = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                stream=True,
                temperature=_pc.temperature if _pc.temperature is not None else None,
                max_tokens=_pc.get_max_tokens() or None,
            )
            async for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        full += delta
                        yield TextDeltaEvent(delta=delta)
            yield FinalTextEvent(text=full)

        return _event_stream()


@model_registry.register_llm("local", "*")
class LocalOllamaLLM(_BaseLocalOpenAI):
    """Local OpenAI-compatible provider (defaulted to Ollama base URL)."""

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
    ) -> None:
        """Delegate to base with the Ollama default URL (``localhost:11434``)."""
        super().__init__(
            config,
            provider="local",
            base_url=(config.local.ollama_base_url or "http://localhost:11434/v1"),
            model_name=model_name,
            **kwargs,
        )


@model_registry.register_llm("local-vllm", "*")
class LocalVllmLLM(_BaseLocalOpenAI):
    """Local OpenAI-compatible provider (defaulted to vLLM base URL)."""

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
    ) -> None:
        """Delegate to base with the vLLM default URL (``localhost:8000``)."""
        super().__init__(
            config,
            provider="local-vllm",
            base_url=(config.local.vllm_base_url or "http://localhost:8000/v1"),
            model_name=model_name,
            **kwargs,
        )


__all__ = ["LocalOllamaLLM", "LocalVllmLLM"]

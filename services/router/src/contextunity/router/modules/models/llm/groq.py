"""Groq LLM provider (OpenAI-compatible API).
Groq is known for its ultra-fast inference using custom LPU chips.
It is OpenAI-compatible at the HTTP level.
"""

from __future__ import annotations

from typing import AsyncIterator

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from openai import NOT_GIVEN

from contextunity.router.core import RouterConfig

from ..base import BaseLLM as BaseModel
from ..registry import model_registry
from ..types import (
    AudioPart,
    FinalTextEvent,
    ModelCapabilities,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextDeltaEvent,
)
from .openai_compat import build_native_openai_messages, generate_asr_openai_compat
from .types import GroqProviderConfig

logger = get_contextunit_logger(__name__)


@model_registry.register_llm("groq", "*")
class GroqLLM(BaseModel):
    """Groq provider (OpenAI-compatible).

    Features ultra-fast Whisper ASR and vision support for compatible models.
    """

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
    ) -> None:
        """Create an ``AsyncOpenAI`` client pointing at the Groq LPU endpoint."""
        try:
            from openai import AsyncOpenAI
        except ImportError as e:
            raise ConfigurationError(
                "GroqLLM requires `openai` package. Install with `pip install openai`."
            ) from e

        self._cfg = config
        self._model_name = (model_name or "").strip() or "llama-3.3-70b-versatile"
        self._model_key = f"groq/{self._model_name}"
        self._base_url = (config.groq.base_url or "").strip() or "https://api.groq.com/openai/v1"

        self._client = AsyncOpenAI(
            api_key=(config.groq.api_key or "skip"),
            base_url=self._base_url,
            max_retries=config.llm.max_retries,
        )
        if kwargs:
            logger.debug("Ignoring unsupported GroqLLM kwargs: %s", sorted(kwargs.keys()))

        self._capabilities = ModelCapabilities(
            supports_text=True, supports_image=True, supports_audio=True
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare modality support for the Groq backend."""
        return self._capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Call the OpenAI-compatible Groq endpoint and return a complete response."""
        if any(isinstance(p, AudioPart) for p in request.parts):
            return await generate_asr_openai_compat(
                request,
                base_url=self._base_url,
                api_key=self._cfg.groq.api_key,
                provider="groq",
                whisper_model="whisper-large-v3",
            )

        messages = build_native_openai_messages(request)
        pc = GroqProviderConfig(**request.provider_config)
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
                provider="groq",
                model_name=self._model_name,
                model_key=f"groq/{self._model_name}",
            ),
        )

    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream token deltas from the OpenAI-compatible Groq endpoint."""
        pc = GroqProviderConfig(**request.provider_config)
        messages = build_native_openai_messages(request)

        async def _event_stream() -> AsyncIterator[ModelStreamEvent]:
            """Yield ``TextDelta`` / ``UsageEvent`` from the OpenAI-compatible Groq endpoint stream."""
            full = ""
            stream = await self._client.chat.completions.create(
                model=self._model_name,
                messages=messages,
                timeout=request.timeout_sec,
                stream=True,
                temperature=pc.temperature if pc.temperature is not None else NOT_GIVEN,
                max_tokens=pc.get_max_tokens() or NOT_GIVEN,
            )
            async for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        full += delta
                        yield TextDeltaEvent(delta=delta)
            yield FinalTextEvent(text=full)

        return _event_stream()


__all__ = ["GroqLLM"]

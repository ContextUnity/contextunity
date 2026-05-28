"""RunPod LLM provider (OpenAI-compatible API).
RunPod Serverless provides OpenAI-compatible endpoints for vLLM and TGI.
Custom workers can support additional modalities.
"""

from __future__ import annotations

from importlib import import_module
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
)
from .openai_compat import build_native_openai_messages
from .types import RunPodProviderConfig

logger = get_contextunit_logger(__name__)


@model_registry.register_llm("runpod", "*")
class RunPodLLM(BaseModel):
    """RunPod provider (OpenAI-compatible).

    Supports text and images for vision models deployed on RunPod.
    """

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: Any
    ) -> None:
        """Create an ``AsyncOpenAI`` client targeting the RunPod serverless endpoint."""
        async_openai_cls = _load_async_openai_class()

        resolved_name = (model_name or "").strip() or "runpod-model"
        super().__init__(provider="runpod", model_name=resolved_name)
        self._cfg = config
        self._base_url = (config.runpod.base_url or "").strip()

        self._client = async_openai_cls(
            api_key=(config.runpod.api_key or "skip"),
            base_url=self._base_url,
            max_retries=config.llm.max_retries,
            **kwargs,
        )

        self._capabilities = ModelCapabilities(
            supports_text=True, supports_image=True, supports_audio=False
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare modality support for the RunPod backend."""
        return self._capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Call the OpenAI-compatible RunPod serverless endpoint and return a complete response."""
        messages = build_native_openai_messages(request)
        pc = RunPodProviderConfig(**request.provider_config)
        kwargs = {
            "model": self._model_name,
            "messages": messages,
            "timeout": request.timeout_sec,
        }
        if pc.temperature is not None:
            kwargs["temperature"] = pc.temperature
        _max = pc.get_max_tokens()
        if _max is not None:
            kwargs["max_tokens"] = _max

        response = await self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        text = str(choice.message.content or "")

        return ModelResponse(
            text=text,
            raw_provider=ProviderInfo(
                provider="runpod",
                model_name=self._model_name,
                model_key=f"runpod/{self._model_name}",
            ),
        )

    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream token deltas from the OpenAI-compatible RunPod serverless endpoint."""
        messages = build_native_openai_messages(request)
        pc = RunPodProviderConfig(**request.provider_config)
        kwargs = {
            "model": self._model_name,
            "messages": messages,
            "timeout": request.timeout_sec,
            "stream": True,
        }
        if pc.temperature is not None:
            kwargs["temperature"] = pc.temperature
        _max = pc.get_max_tokens()
        if _max is not None:
            kwargs["max_tokens"] = _max

        async def _event_stream() -> AsyncIterator[ModelStreamEvent]:
            """Yield ``TextDelta`` / ``UsageEvent`` from the OpenAI-compatible RunPod serverless endpoint stream."""
            full = ""
            stream = await self._client.chat.completions.create(**kwargs)
            async for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        full += delta
                        yield TextDeltaEvent(delta=delta)
            yield FinalTextEvent(text=full)

        return _event_stream()


__all__ = ["RunPodLLM"]


def _load_async_openai_class() -> type[Any]:
    """Load ``AsyncOpenAI`` from Langfuse wrapper, falling back to ``openai``.

    Raises:
        ConfigurationError: If neither ``langfuse`` nor ``openai`` is installed.
    """
    try:
        return import_module("langfuse.openai").AsyncOpenAI
    except ImportError:
        try:
            return import_module("openai").AsyncOpenAI
        except ImportError as e:
            raise ConfigurationError(
                "RunPodLLM requires `openai` package. Install with `pip install openai`."
            ) from e

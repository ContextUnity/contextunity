"""Inception Labs LLM provider (OpenAI-compatible API).

Mercury-2 is a diffusion-based language model from Inception Labs.
It is fully OpenAI-compatible at the HTTP level.

Docs: https://docs.inceptionlabs.ai/get-started/models
"""

from __future__ import annotations

from typing import AsyncIterator

from contextrouter.core import Config
from contextrouter.core.tokens import ContextToken

from ..base import BaseModel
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
from ._openai_compat import build_openai_messages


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

    def __init__(self, config: Config, *, model_name: str | None = None, **kwargs: object) -> None:
        try:
            from langchain_openai import ChatOpenAI
        except Exception as e:  # pragma: no cover
            raise ImportError("InceptionLLM requires `contextrouter[models-openai]`.") from e

        self._cfg = config
        self._model_name = (model_name or "").strip() or "mercury-2"
        
        # Support kwargs overrides (e.g. from ContextUnit metadata/payload)
        kw_api_key = kwargs.pop("api_key", None)
        kw_base_url = kwargs.pop("base_url", None)

        self._base_url = (
            kw_base_url or config.inception.base_url or "https://api.inceptionlabs.ai/v1"
        ).strip()

        # If project passed an API key via ContextUnit, use it instead of router env
        final_api_key = kw_api_key or config.inception.api_key or None

        self._model = ChatOpenAI(
            model=self._model_name,
            api_key=final_api_key,
            base_url=self._base_url,
            max_retries=config.llm.max_retries,
            **kwargs,
        )

        self._capabilities = ModelCapabilities(
            supports_text=True, supports_image=False, supports_audio=False
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        return self._capabilities

    async def generate(
        self, request: ModelRequest, *, token: ContextToken | None = None
    ) -> ModelResponse:
        _ = token
        messages = build_openai_messages(request)

        bind_kwargs: dict[str, object] = {
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
            "timeout": request.timeout_sec,
        }

        # Pass reasoning_effort from config if set
        reasoning_effort = self._cfg.inception.reasoning_effort
        if reasoning_effort:
            bind_kwargs["reasoning_effort"] = reasoning_effort

        model = self._model.bind(**bind_kwargs)
        msg = await model.ainvoke(messages)
        text = getattr(msg, "content", "")

        return ModelResponse(
            text=str(text or ""),
            raw_provider=ProviderInfo(
                provider="inception",
                model_name=self._model_name,
                model_key=f"inception/{self._model_name}",
            ),
        )

    async def stream(
        self, request: ModelRequest, *, token: ContextToken | None = None
    ) -> AsyncIterator[ModelStreamEvent]:
        _ = token
        messages = build_openai_messages(request)

        bind_kwargs: dict[str, object] = {
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
            "timeout": request.timeout_sec,
        }

        reasoning_effort = self._cfg.inception.reasoning_effort
        if reasoning_effort:
            bind_kwargs["reasoning_effort"] = reasoning_effort

        model = self._model.bind(**bind_kwargs)

        full = ""
        async for chunk in model.astream(messages):
            delta = getattr(chunk, "content", None)
            if isinstance(delta, str) and delta:
                full += delta
                yield TextDeltaEvent(delta=delta)
        yield FinalTextEvent(text=full)


__all__ = ["InceptionLLM"]

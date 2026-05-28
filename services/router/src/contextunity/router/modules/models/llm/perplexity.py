"""Perplexity LLM provider (Perplexity Sonar API).
Perplexity provides LLM with built-in search capabilities.
Uses Llama models with real-time web search.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx
from contextunity.core import get_contextunit_logger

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
    TextPart,
    UsageStats,
)
from .types import PerplexityProviderConfig

logger = get_contextunit_logger(__name__)

# Default model
DEFAULT_MODEL = "sonar"


@model_registry.register_llm("perplexity", "*")
class PerplexityLLM(BaseModel):
    """Perplexity LLM provider with built-in search.

    Supports:
    - Real-time web search (sonar-*-online models)
    - Citations and sources
    - Search recency filtering
    """

    def __init__(
        self,
        config: RouterConfig,
        *,
        model_name: str | None = None,
        search_recency_filter: str | None = "day",
        return_citations: bool = True,
        **kwargs: object,
    ) -> None:
        """Create an ``AsyncOpenAI`` client targeting the Perplexity search-augmented inference API."""
        resolved_name = (model_name or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        super().__init__(provider="perplexity", model_name=resolved_name)
        self._cfg = config
        self._search_recency_filter = search_recency_filter
        self._return_citations = return_citations
        self._base_url = "https://api.perplexity.ai"

        self._capabilities = ModelCapabilities(
            supports_text=True,
            supports_image=False,
            supports_audio=False,
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        """Declare modality support for the Perplexity backend."""
        return self._capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Call the Perplexity chat completions API and return a complete response."""
        pc = PerplexityProviderConfig(**request.provider_config)
        messages = self._build_messages(request)

        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": messages,
            "temperature": pc.temperature or 0.7,
        }

        _max = pc.get_max_tokens()
        if _max:
            payload["max_tokens"] = _max

        # Search-specific options - enable for all models (Perplexity has built-in search)
        if self._search_recency_filter:
            payload["search_recency_filter"] = self._search_recency_filter
        if self._return_citations:
            payload["return_citations"] = self._return_citations

        logger.debug(
            "Perplexity request: model=%s, recency=%s",
            self._model_name,
            self._search_recency_filter,
        )

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._cfg.perplexity.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=request.timeout_sec or 60.0,
            )
            response.raise_for_status()
            data = response.json()

        choice = data.get("choices", [{}])[0]
        content = choice.get("message", {}).get("content", "")
        # Citations available in data.get("citations", []) for online models

        usage = self._extract_usage(data)

        return ModelResponse(
            text=content,
            usage=usage,
            raw_provider=ProviderInfo(
                provider="perplexity",
                model_name=self._model_name,
                model_key=f"perplexity/{self._model_name}",
            ),
        )

    def _stream(
        self,
        request: ModelRequest,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Stream token deltas from the Perplexity chat completions API."""
        pc = PerplexityProviderConfig(**request.provider_config)
        messages = self._build_messages(request)

        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": messages,
            "temperature": pc.temperature or 0.7,
            "stream": True,
        }

        _max = pc.get_max_tokens()
        if _max:
            payload["max_tokens"] = _max

        # Search-specific options - enable for all models
        if self._search_recency_filter:
            payload["search_recency_filter"] = self._search_recency_filter
        if self._return_citations:
            payload["return_citations"] = self._return_citations

        async def _event_stream() -> AsyncIterator[ModelStreamEvent]:
            """Yield ``TextDelta`` / ``UsageEvent`` from the Perplexity chat completions API stream."""
            async with httpx.AsyncClient() as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._cfg.perplexity.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=request.timeout_sec or 60.0,
                ) as response:
                    response.raise_for_status()
                    full = ""

                    async for line in response.aiter_lines():
                        if not line.startswith("data: "):
                            continue

                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break

                        try:
                            chunk = json.loads(data_str)
                            delta = (
                                chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            )
                            if delta:
                                full += delta
                                yield TextDeltaEvent(delta=delta)
                        except json.JSONDecodeError:
                            continue

                    yield FinalTextEvent(text=full)

        return _event_stream()

    def _build_messages(self, request: ModelRequest) -> list[dict[str, str]]:
        """Convert ``ModelRequest`` to Perplexity messages format."""
        messages = []

        if request.system:
            messages.append(
                {
                    "role": "system",
                    "content": request.system,
                }
            )

        # Handle parts - only text supported
        user_content = ""
        for part in request.parts:
            if isinstance(part, TextPart):
                user_content += part.text

        if user_content:
            messages.append(
                {
                    "role": "user",
                    "content": user_content,
                }
            )

        return messages

    def _extract_usage(self, data: dict[str, Any]) -> UsageStats | None:
        """Extract token usage statistics from the provider response."""
        try:
            usage = data.get("usage", {})
            if usage:
                return UsageStats(
                    input_tokens=int(usage.get("prompt_tokens") or 0),
                    output_tokens=int(usage.get("completion_tokens") or 0),
                    total_tokens=int(usage.get("total_tokens") or 0),
                )
        except Exception:
            pass
        return None


__all__ = ["PerplexityLLM"]

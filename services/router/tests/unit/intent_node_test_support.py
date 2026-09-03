"""Typed public model-registry seam for intent-node tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator
from typing import ClassVar

import pytest

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models import ModelRegistry
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
)


class IntentResponseModel(BaseLLM):
    """Model response fixture used through the public registry boundary."""

    response_text: ClassVar[str] = ""

    def __init__(
        self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
    ) -> None:
        del config, kwargs
        super().__init__(provider="test", model_name=model_name or "intent")

    @classmethod
    def configure_response(cls, response_text: str) -> None:
        cls.response_text = response_text

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        return ModelResponse(
            text=self.response_text,
            raw_provider=ProviderInfo(
                provider="test",
                model_name="intent",
                model_key="test/intent",
            ),
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        yield FinalTextEvent(text="")


@pytest.fixture
def intent_model_runtime() -> Iterator[tuple[ModelRegistry, Callable[[str], None]]]:
    """Provide an isolated registry and typed response configurator per test."""
    registry = ModelRegistry()
    registry.register_llm("test", "intent")(IntentResponseModel)
    previous = IntentResponseModel.response_text
    try:
        yield registry, IntentResponseModel.configure_response
    finally:
        IntentResponseModel.configure_response(previous)

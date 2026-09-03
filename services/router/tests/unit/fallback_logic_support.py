"""Typed registered-provider lifecycle for fallback tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    ErrorEvent,
    FinalTextEvent,
    ModelCapabilities,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    UsageStats,
)


@dataclass(frozen=True)
class ProviderPlan:
    text: str | None = "accepted"
    error: Exception | None = None
    stream_error: bool = False
    cost: float | None = None
    capabilities: ModelCapabilities = field(
        default_factory=lambda: ModelCapabilities(supports_text=True)
    )


@dataclass
class ProviderLifecycle:
    plans: dict[str, ProviderPlan]
    attempts: list[str]


class ControlledProvider(BaseLLM):
    """Registered provider whose lifecycle records public invocation order."""

    lifecycle = ProviderLifecycle(plans={}, attempts=[])

    def __init__(self, config: RouterConfig, **kwargs: object) -> None:
        del config
        model_name = kwargs.get("model_name")
        assert isinstance(model_name, str)
        super().__init__(provider="controlled", model_name=model_name)
        self.plan = self.lifecycle.plans[model_name]

    @property
    def capabilities(self) -> ModelCapabilities:
        return self.plan.capabilities

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        self.lifecycle.attempts.append(self.provider_info.model_name)
        if self.plan.error is not None:
            raise self.plan.error
        assert self.plan.text is not None
        usage = UsageStats(total_cost=self.plan.cost) if self.plan.cost is not None else None
        return ModelResponse(text=self.plan.text, raw_provider=self.provider_info, usage=usage)

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        self.lifecycle.attempts.append(self.provider_info.model_name)
        if self.plan.error is not None:
            raise self.plan.error
        if self.plan.stream_error:
            yield ErrorEvent(error="provider unavailable")
            return
        assert self.plan.text is not None
        yield TextDeltaEvent(delta=self.plan.text)
        yield FinalTextEvent(text=self.plan.text)

"""Private gateway bridge for provider attempts inside ``FallbackModel``.

``FallbackModel`` owns candidate selection, while ``ModelInvocationGateway``
owns attempt identities and evidence.  The context-local executor keeps that
ownership split without making provider implementations depend on the
gateway.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextvars import ContextVar, Token
from typing import Protocol, runtime_checkable

from .base import BaseLLM
from .types import ModelRequest, ModelResponse, ModelStreamEvent


@runtime_checkable
class FallbackProviderAttemptExecutor(Protocol):
    """Run one selected fallback candidate through the active gateway."""

    async def generate(self, model: BaseLLM, request: ModelRequest) -> ModelResponse:
        """Generate through one child provider attempt."""
        ...

    def stream(
        self,
        model: BaseLLM,
        request: ModelRequest,
    ) -> AsyncGenerator[ModelStreamEvent, None]:
        """Stream through one child provider attempt."""
        ...


_active_fallback_provider_attempt_executor: ContextVar[FallbackProviderAttemptExecutor | None] = (
    ContextVar("fallback_provider_attempt_executor", default=None)
)


def get_fallback_provider_attempt_executor() -> FallbackProviderAttemptExecutor | None:
    """Return the active logical invocation's child-attempt executor."""
    return _active_fallback_provider_attempt_executor.get()


def set_fallback_provider_attempt_executor(
    executor: FallbackProviderAttemptExecutor,
) -> Token[FallbackProviderAttemptExecutor | None]:
    """Install one gateway-owned executor for the current logical invocation."""
    return _active_fallback_provider_attempt_executor.set(executor)


def reset_fallback_provider_attempt_executor(
    token: Token[FallbackProviderAttemptExecutor | None],
) -> None:
    """Restore the caller's fallback-attempt context."""
    _active_fallback_provider_attempt_executor.reset(token)


__all__ = [
    "FallbackProviderAttemptExecutor",
    "get_fallback_provider_attempt_executor",
    "reset_fallback_provider_attempt_executor",
    "set_fallback_provider_attempt_executor",
]

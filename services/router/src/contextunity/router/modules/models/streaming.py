"""Per-invocation ownership for provider text streams."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Literal

from .types import (
    ErrorEvent,
    FinalTextEvent,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextDeltaEvent,
    UsageEvent,
    UsageStats,
)

type ModelStreamState = Literal["START", "CHUNK", "USAGE", "COMPLETE", "ERROR"]
type StreamFactory = Callable[[], AsyncIterator[ModelStreamEvent]]
type StreamCloser = Callable[[object], Awaitable[None]]


class ModelStream(AsyncIterator[ModelStreamEvent]):
    """Forward one provider stream while owning its response and terminal state."""

    __slots__ = (
        "_close_delegate",
        "_delegate",
        "_delegate_closed",
        "_factory",
        "_model_name",
        "_provider_info",
        "_response",
        "_started",
        "_state",
        "_text",
        "_usage",
        "_saw_error",
        "_closed",
    )

    def __init__(
        self,
        factory: StreamFactory,
        close_delegate: StreamCloser,
        *,
        model_name: str,
        provider_info: ProviderInfo,
    ) -> None:
        self._factory = factory
        self._close_delegate = close_delegate
        self._model_name = model_name
        self._provider_info = provider_info
        self._delegate: AsyncIterator[ModelStreamEvent] | None = None
        self._delegate_closed = False
        self._started = False
        self._closed = False
        self._saw_error = False
        self._state: ModelStreamState = "START"
        self._text = ""
        self._usage: UsageStats | None = None
        self._response: ModelResponse | None = None

    def __aiter__(self) -> ModelStream:
        """Return this stream's per-invocation asynchronous iterator."""
        return self

    async def __anext__(self) -> ModelStreamEvent:
        """Forward the next provider event and update owned completion state."""
        if self._closed:
            raise StopAsyncIteration

        try:
            if not self._started:
                self._started = True
                self._delegate = self._factory()
            if self._delegate is None:
                raise RuntimeError("Provider stream factory returned no iterator")
            event = await anext(self._delegate)
            self._record(event)
        except StopAsyncIteration:
            try:
                await self._close_provider()
            except BaseException:
                self._state = "ERROR"
                self._closed = True
                raise
            self._closed = True
            if self._saw_error:
                self._state = "ERROR"
            else:
                self._state = "COMPLETE"
                self._response = ModelResponse(
                    text=self._text,
                    usage=self._usage,
                    raw_provider=self._provider_info,
                )
            raise
        except BaseException:
            self._state = "ERROR"
            self._closed = True
            await self._close_provider()
            raise

        return event

    @property
    def state(self) -> ModelStreamState:
        """Return the most recent state owned by this stream."""
        return self._state

    @property
    def response(self) -> ModelResponse | None:
        """Return the completed model response after normal end of stream."""
        return self._response

    async def aclose(self) -> None:
        """Close an unfinished provider stream without fabricating completion."""
        if self._closed:
            return
        self._closed = True
        try:
            await self._close_provider()
        except BaseException:
            self._state = "ERROR"
            raise

    def _record(self, event: ModelStreamEvent) -> None:
        """Update accumulated response data while preserving event objects."""
        if isinstance(event, ErrorEvent):
            self._saw_error = True
            self._state = "ERROR"
            return
        if isinstance(event, TextDeltaEvent):
            self._text += event.delta
            if not self._saw_error:
                self._state = "CHUNK"
        elif isinstance(event, FinalTextEvent):
            self._text = event.text
            if not self._saw_error:
                self._state = "CHUNK"
        elif isinstance(event, UsageEvent):
            if event.usage.total_cost is None:
                _ = event.usage.estimate_cost(self._model_name)
            self._usage = event.usage
            if not self._saw_error:
                self._state = "USAGE"

    async def _close_provider(self) -> None:
        """Close the provider iterator at most once."""
        if self._delegate is None or self._delegate_closed:
            return
        self._delegate_closed = True
        await self._close_delegate(self._delegate)

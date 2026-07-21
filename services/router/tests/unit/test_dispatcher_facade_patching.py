"""Regression tests for legacy dispatcher runtime dependency seams."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import TypeGuard
from unittest.mock import ANY

import pytest
from contextunity.core import ContextToken
from contextunity.core.tokens import TokenBuilder
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.cortex.dispatcher_agent.types import DispatcherState
from contextunity.router.cortex.services import dispatcher
from contextunity.router.cortex.types import ExecutionMetadata, StateUpdate


class _FailingStateGraph:
    checkpointer: object | None = object()

    async def aget_state(self, config: RunnableConfig, /) -> object:
        _ = config
        raise RuntimeError("checkpoint unavailable")


class _RuntimeGraph:
    checkpointer: object | None = None

    async def ainvoke(
        self,
        input: DispatcherState,
        /,
        *,
        config: RunnableConfig | None = None,
    ) -> object:
        _ = config
        return input

    def astream(
        self,
        input: DispatcherState,
        /,
        *,
        config: RunnableConfig | None = None,
    ) -> AsyncIterator[StateUpdate]:
        _ = input, config
        return self._events()

    async def _events(self) -> AsyncIterator[StateUpdate]:
        yield {"final_response": "streamed"}


class _StrictLogger:
    def __init__(self) -> None:
        self.events: list[tuple[str, tuple[object, ...]]] = []

    def warning(self, event: str, *args: object) -> None:
        self.events.append((event, args))


def _token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={"user_id": "dispatcher-user"},
        permissions=["router:execute"],
        ttl_s=3600,
        allowed_tenants=["tenant-a"],
    )


def _config(
    tenant_id: str,
    session_id: str,
    platform: str,
    metadata: ExecutionMetadata | None,
    access_token: ContextToken,
) -> RunnableConfig:
    _ = tenant_id, session_id, platform, metadata, access_token
    return RunnableConfig()


@pytest.mark.asyncio
async def test_deduplicate_warning_preserves_legacy_logger_call_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real dedup path must not add logger keyword arguments."""
    service = dispatcher.DispatcherService()
    logger = _StrictLogger()
    monkeypatch.setattr(service, "_graph", _FailingStateGraph())
    monkeypatch.setattr(dispatcher, "logger", logger)

    messages: Sequence[BaseMessage] = [HumanMessage(content="new")]
    result = await service._deduplicate_messages(messages, RunnableConfig())

    assert result is messages
    assert logger.events == [("Dedup: failed to read state: %s", (ANY,))]


@pytest.mark.asyncio
async def test_invoke_and_stream_run_without_vendor_callback_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dispatcher runtime uses only its Brain-first callback configuration."""
    service = dispatcher.DispatcherService()

    def state_guard(value: object) -> TypeGuard[DispatcherState]:
        return isinstance(value, dict)

    def stream_event(event: object) -> StateUpdate:
        assert isinstance(event, dict)
        return {"final_response": str(event.get("final_response", ""))}

    monkeypatch.setattr(service, "_graph", _RuntimeGraph())
    monkeypatch.setattr(service, "_initialized", True)
    monkeypatch.setattr(service, "_build_config", _config)
    monkeypatch.setattr(dispatcher, "is_dispatcher_state", state_guard)
    monkeypatch.setattr(dispatcher, "validated_dispatcher_stream_event", stream_event)

    messages: Sequence[BaseMessage] = [HumanMessage(content="hello")]
    token = _token()
    invoked = await service.invoke(
        messages,
        access_token=token,
        tenant_id="tenant-a",
        trace_id="invoke-trace",
    )
    streamed = [
        event
        async for event in service.stream(
            messages,
            access_token=token,
            tenant_id="tenant-a",
            trace_id="stream-trace",
        )
    ]

    assert invoked["trace_id"] == "invoke-trace"
    assert streamed == [{"final_response": "streamed"}]
    assert not hasattr(dispatcher, "trace_context")

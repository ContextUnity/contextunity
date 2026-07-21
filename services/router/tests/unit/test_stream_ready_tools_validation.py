"""Executor-ready tool allowlist validation for the closed delivery protocol."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.sdk.streaming.delivery import (
    DeliveryProtocolError,
    ExecutorReady,
    ExecutorRegistered,
    parse_delivery_message,
)
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload

from contextunity.router.service.mixins.stream import StreamMixin


class _FakeStreamHost(StreamMixin):
    def __init__(self, project_tools: dict[str, list[str]]) -> None:
        self._project_tools = project_tools


def _auth() -> VerifiedAuthContext:
    binding = ProjectBound("proj_x")
    token = ContextToken(
        token_id="executor-test",
        project_binding=binding,
        allowed_tenants=("proj_x",),
        permissions=("stream:executor",),
    )
    return VerifiedAuthContext.from_token(token, "token", project_binding=binding)


def _ready(*tools: str) -> contextunit_pb2.ContextUnit:
    message = ExecutorReady(
        project_id="proj_x",
        executor_instance_id=uuid4(),
        tools=list(tools),
        resume_window_seconds=300,
    )
    return ContextUnit(payload=message.to_payload()).to_protobuf(contextunit_pb2)


async def _requests(
    message: contextunit_pb2.ContextUnit,
) -> AsyncIterator[contextunit_pb2.ContextUnit]:
    yield message


def _protocol_messages(
    sent: asyncio.Queue[ContextUnitPayload | None],
) -> list[DeliveryProtocolError | ExecutorRegistered]:
    messages: list[DeliveryProtocolError | ExecutorRegistered] = []
    while not sent.empty():
        payload = sent.get_nowait()
        if payload is None:
            continue
        parsed = parse_delivery_message(payload)
        assert isinstance(parsed, (DeliveryProtocolError, ExecutorRegistered))
        messages.append(parsed)
    return messages


@pytest.mark.asyncio
async def test_ready_with_unregistered_tool_is_rejected() -> None:
    host = _FakeStreamHost({"proj_x": ["registered_tool"]})
    sent: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
    manager = MagicMock()
    ctx = MagicMock()
    ctx.abort = AsyncMock()

    await host.stream_reader(_requests(_ready("unknown_tool")), manager, sent, ctx, _auth())

    messages = _protocol_messages(sent)
    assert any(
        isinstance(message, DeliveryProtocolError) and message.error_code == "unregistered_tool"
        for message in messages
    )
    manager.register.assert_not_called()


@pytest.mark.asyncio
async def test_ready_with_subset_of_registered_tools_passes() -> None:
    host = _FakeStreamHost({"proj_x": ["alpha", "beta", "gamma"]})
    sent: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
    manager = MagicMock()
    ctx = MagicMock()
    ctx.abort = AsyncMock()

    await host.stream_reader(_requests(_ready("alpha", "beta")), manager, sent, ctx, _auth())

    manager.register.assert_called_once()
    call_args = manager.register.call_args.args
    assert call_args[0] == "proj_x"
    assert set(call_args[2]) == {"alpha", "beta"}
    assert any(isinstance(message, ExecutorRegistered) for message in _protocol_messages(sent))

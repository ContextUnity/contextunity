"""Finite async request stream shared by delivery-protocol tests."""

from __future__ import annotations

from contextunity.core import contextunit_pb2


class _AsyncIterator:
    def __init__(self, messages: list[contextunit_pb2.ContextUnit]) -> None:
        self._messages = messages

    def __aiter__(self) -> _AsyncIterator:
        return self

    async def __anext__(self) -> contextunit_pb2.ContextUnit:
        if not self._messages:
            raise StopAsyncIteration
        return self._messages.pop(0)


__all__ = ["_AsyncIterator"]

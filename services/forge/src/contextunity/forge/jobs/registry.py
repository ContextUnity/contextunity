"""Closed in-process handler registry for admitted Forge job kinds."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from .contracts import ALLOWED_JOB_KINDS, ClaimedJob
from .errors import ForgeJobInvalidArgumentError

JobHandler = Callable[[ClaimedJob], Awaitable[None]]


class ForgeJobRegistry:
    """Bind closed versioned kinds to handlers at the supervisor composition root."""

    def __init__(self) -> None:
        self._handlers: dict[str, JobHandler] = {}

    def register(self, kind: str, handler: JobHandler) -> None:
        if kind not in ALLOWED_JOB_KINDS:
            raise ForgeJobInvalidArgumentError("Unregistered Forge job kind")
        if kind in self._handlers:
            raise ForgeJobInvalidArgumentError("Forge job kind already has a handler")
        self._handlers[kind] = handler

    def resolve(self, kind: str) -> JobHandler | None:
        return self._handlers.get(kind)


__all__ = ["ForgeJobRegistry", "JobHandler"]

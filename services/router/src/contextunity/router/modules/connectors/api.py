"""API connector -- HTTP/REST data source adapter (stub, extend per integration)."""

from __future__ import annotations

from typing import AsyncIterator

from contextunity.core import ContextUnit

from contextunity.router.core.interfaces import BaseConnector


class APIConnector(BaseConnector):
    """Stub connector for HTTP/REST APIs — subclass and implement ``connect()`` per integration."""

    def __init__(self, *, endpoint: str, headers: dict[str, str] | None = None) -> None:
        """Store the target *endpoint* URL and optional request *headers*."""
        self._endpoint = endpoint
        self._headers = headers or {}

    async def connect(self) -> AsyncIterator[ContextUnit]:
        """Not implemented — subclasses must provide fetch + pagination logic."""
        raise NotImplementedError(
            "APIConnector is a stub. Implement fetch + paging/streaming as needed."
        )
        yield  # type: ignore


__all__ = ["APIConnector"]

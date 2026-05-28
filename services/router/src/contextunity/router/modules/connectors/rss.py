"""RSS connector -- feed polling and article extraction adapter (stub, extend per integration)."""

from __future__ import annotations

from typing import AsyncIterator

from contextunity.core import ContextUnit

from contextunity.router.core.interfaces import BaseConnector


class RSSConnector(BaseConnector):
    """Stub connector for RSS/Atom feeds — subclass and implement ``connect()`` to parse entries."""

    def __init__(self, *, feed_url: str) -> None:
        """Store the target *feed_url*."""
        self._feed_url = feed_url

    async def connect(self) -> AsyncIterator[ContextUnit]:
        """Not implemented — subclasses must provide feed parsing and item extraction logic."""
        raise NotImplementedError(
            "RSSConnector is a stub. Implement feed parsing and item extraction."
        )
        yield  # pragma: no cover


__all__ = ["RSSConnector"]

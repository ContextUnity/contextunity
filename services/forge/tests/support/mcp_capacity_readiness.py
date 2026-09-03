"""Public admission result barriers for Forge MCP capacity tests."""

from __future__ import annotations

import asyncio


class AdmissionReadiness:
    """Observe each completed workspace-admission enqueue through its result."""

    def __init__(self) -> None:
        self._results: asyncio.Queue[str] = asyncio.Queue()

    def signal(self, result: str | None) -> str | None:
        """Publish a successful enqueue result without changing it."""
        if result is not None:
            self._results.put_nowait(result)
        return result

    async def wait(self) -> str:
        """Return the next admitted ticket result within the bounded test deadline."""
        async with asyncio.timeout(5):
            return await self._results.get()


__all__ = ["AdmissionReadiness"]

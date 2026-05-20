"""Connector tool wrappers.
These wrappers allow agents to treat connectors as standard callable tools.
"""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core import ContextUnit

from contextunity.router.core.interfaces import BaseConnector


@dataclass(frozen=True)
class ConnectorTool:
    """Minimal connector-as-tool wrapper."""

    name: str
    connector: BaseConnector

    async def run(self) -> list[ContextUnit]:
        """Run the core execution loop."""
        out: list[ContextUnit] = []
        stream = self.connector.connect()
        # If connect() is an async generator, iterate directly.
        # If it's a coroutine returning AsyncIterator, await first.
        if not hasattr(stream, "__aiter__"):
            stream = await stream
        async for env in stream:
            out.append(env)
        return out


__all__ = ["ConnectorTool"]

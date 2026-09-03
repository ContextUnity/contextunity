"""Read-only Forge MCP projection of canonical Brain CellEdge traversal."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core import BrainClient
from contextunity.core.cell_edges import CellGraphTraversal, TraverseCellGraphInput
from fastmcp import FastMCP

from contextunity.forge.lab.brain_client import (
    bounded_mcp_brain_interaction,
    brain_client_from_operator_bearer,
)


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    client = brain_client_from_operator_bearer(label="cell-edges")
    try:
        yield client
    finally:
        await client.close()


async def traverse_cell_graph(request: TraverseCellGraphInput) -> CellGraphTraversal:
    """Traverse authorized CellEdge topology without Cell content."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        return await brain.traverse_cell_graph(request)


def register(mcp: FastMCP) -> None:
    """Register read-only CellEdge traversal for local and HTTP transports."""
    mcp.tool(
        name="traverse_cell_graph",
        title="Traverse Cell Graph",
        tags={"brain", "cell-edges", "query"},
        annotations={
            "title": "Traverse Cell Graph",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )(traverse_cell_graph)


__all__ = ["register", "traverse_cell_graph"]

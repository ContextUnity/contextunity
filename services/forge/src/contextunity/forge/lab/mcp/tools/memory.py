"""Bounded read-only MCP callers for canonical Brain memory contracts."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from contextunity.core import BrainClient
from contextunity.core.context_retrieval import (
    RetrieveContextExplanation,
    RetrieveContextRequest,
)
from contextunity.core.exceptions import register_error
from contextunity.core.search_cells import (
    SearchCellsCellItem,
    SearchCellsItem,
    SearchCellsRequest,
    SearchCellsSummaryItem,
)
from fastmcp import FastMCP
from pydantic import BeforeValidator, TypeAdapter

from contextunity.forge.lab.brain_client import (
    bounded_mcp_brain_interaction,
    brain_client_from_operator_bearer,
)
from contextunity.forge.lab.core.exceptions import ContextForgeLabError

_MAX_RESPONSE_BYTES = 96 * 1024
_SEARCH_ITEMS = TypeAdapter(list[SearchCellsItem])


@register_error("FORGE_MEMORY_RESPONSE_TOO_LARGE")
class ForgeMemoryResponseTooLargeError(ContextForgeLabError):
    """A memory read exceeds the Forge MCP public response budget."""

    code = "FORGE_MEMORY_RESPONSE_TOO_LARGE"
    message = "Memory response exceeds the Forge MCP response budget"
    retryable = False
    remedy = None


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    client = brain_client_from_operator_bearer(label="memory")
    try:
        yield client
    finally:
        await client.close()


async def search_cells(
    request: Annotated[SearchCellsRequest, BeforeValidator(SearchCellsRequest.model_validate)],
) -> list[SearchCellsItem]:
    """Search scoped Cells and return canonical cells followed by one terminal summary."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        result = await brain.search_cells(
            tenant_id=request.tenant_id,
            query_text=request.query_text,
            scope=request.scope,
            cell_kinds=request.cell_kinds,
            source_types=request.source_types,
            metadata_filter=request.metadata_filter,
            limit=request.limit,
            retrieval_strategy=request.retrieval_strategy,
        )
    items: list[SearchCellsItem] = [SearchCellsCellItem(cell=cell) for cell in result.cells]
    items.append(SearchCellsSummaryItem(summary=result.summary))
    if len(_SEARCH_ITEMS.dump_json(items)) + len(b'{"result":}') > _MAX_RESPONSE_BYTES:
        raise ForgeMemoryResponseTooLargeError()
    return items


async def retrieve_context_explanation(
    request: Annotated[
        RetrieveContextRequest, BeforeValidator(RetrieveContextRequest.model_validate)
    ],
) -> RetrieveContextExplanation:
    """Explain graph-first retrieval and its single vector fallback without content or refs."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        result = await brain.retrieve_context(request)
    explanation = result.explanation
    if len(explanation.model_dump_json().encode()) > _MAX_RESPONSE_BYTES:
        raise ForgeMemoryResponseTooLargeError()
    return explanation


def register(mcp: FastMCP) -> None:
    """Register scoped Cell search and redacted retrieval explanation on both transports."""
    for name, title, operation in (
        ("search_cells", "Search Cells", search_cells),
        ("retrieve_context_explanation", "Explain Context Retrieval", retrieve_context_explanation),
    ):
        mcp.tool(
            name=name,
            title=title,
            tags={"brain", "memory", "query"},
            annotations={
                "title": title,
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        )(operation)


__all__ = [
    "ForgeMemoryResponseTooLargeError",
    "register",
    "retrieve_context_explanation",
    "search_cells",
]

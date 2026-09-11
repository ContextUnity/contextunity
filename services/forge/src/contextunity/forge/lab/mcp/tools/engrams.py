"""Bounded Forge MCP consumers for Brain-owned parent-pinned Engram Views."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from contextunity.core import BrainClient
from contextunity.core.engram_view import (
    EngramMarkdownResponse,
    EngramViewExpandResponse,
    EngramViewFocusResponse,
    EngramViewRequest,
    EngramViewResponse,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
)
from contextunity.core.exceptions import register_error
from contextunity.core.search_cells import SearchScope
from fastmcp import FastMCP
from pydantic import BaseModel, Field

from contextunity.forge.lab.brain_client import (
    bounded_mcp_brain_interaction,
    brain_client_from_operator_bearer,
)
from contextunity.forge.lab.core.exceptions import ContextForgeLabError

_MAX_RESPONSE_BYTES = 96 * 1024
_RESOURCE_URI = (
    "engram://view/{engram_id}/{expected_revision}/{expected_source_hash}/{expected_content_hash}"
)


@register_error("FORGE_ENGRAM_VIEW_UNAVAILABLE")
class ForgeEngramViewUnavailableError(ContextForgeLabError):
    """Neither an authorized View nor its canonical fallback was available."""

    code = "FORGE_ENGRAM_VIEW_UNAVAILABLE"
    message = "Engram View is unavailable"
    retryable = False
    remedy = None


@register_error("FORGE_ENGRAM_VIEW_RESPONSE_TOO_LARGE")
class ForgeEngramViewResponseTooLargeError(ContextForgeLabError):
    """An SDK response exceeded the Forge MCP public response budget."""

    code = "FORGE_ENGRAM_VIEW_RESPONSE_TOO_LARGE"
    message = "Engram View response exceeds the Forge MCP response budget"
    retryable = False
    remedy = None


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    client = brain_client_from_operator_bearer(label="engram-views")
    try:
        yield client
    finally:
        await client.close()


def _bounded(response: BaseModel) -> None:
    if len(response.model_dump_json().encode()) > _MAX_RESPONSE_BYTES:
        raise ForgeEngramViewResponseTooLargeError()


async def get_engram_view(
    request: EngramViewRequest,
) -> EngramViewResponse | EngramMarkdownResponse:
    """Read an exact Brain View, then only its SDK-authorized Markdown fallback."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        view = await brain.get_engram_view(request)
        if view is not None:
            response = EngramViewResponse(view=view)
        else:
            record = await brain.get_engram(engram_id=str(request.engram_id), scope=request.scope)
            if record is None:
                raise ForgeEngramViewUnavailableError()
            response = EngramMarkdownResponse(record=record)
    _bounded(response)
    return response


async def focus_engram_view(request: FocusEngramViewRequest) -> EngramViewFocusResponse:
    """Forward one bounded line focus to Brain under the caller's verified bearer."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        response = await brain.focus_engram_view(request)
    _bounded(response)
    return response


async def expand_engram_view(request: ExpandEngramViewRequest) -> EngramViewExpandResponse:
    """Forward one closed evidence-reference expansion to Brain unchanged."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        response = await brain.expand_engram_view(request)
    _bounded(response)
    return response


async def read_engram_view_resource(
    engram_id: UUID,
    expected_revision: Annotated[int, Field(ge=1)],
    expected_source_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
    expected_content_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
) -> EngramViewResponse | EngramMarkdownResponse:
    """Read one tenant-scoped View resource using all parent freshness pins."""
    return await get_engram_view(
        EngramViewRequest(
            engram_id=engram_id,
            scope=SearchScope(mode="tenant"),
            expected_revision=expected_revision,
            expected_source_hash=expected_source_hash,
            expected_content_hash=expected_content_hash,
        )
    )


def register(mcp: FastMCP) -> None:
    """Register read-only View resource and tools for both Forge transports."""
    annotations = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    mcp.resource(
        _RESOURCE_URI,
        name="engram_view",
        title="Read Engram View",
        description="Read one exact parent-pinned Engram View or its authorized Markdown fallback.",
        mime_type="application/json",
        tags={"brain", "engram", "view"},
        annotations={**annotations, "title": "Read Engram View"},
    )(read_engram_view_resource)
    for name, title, operation in (
        ("get_engram_view", "Read Engram View", get_engram_view),
        ("focus_engram_view", "Focus Engram View", focus_engram_view),
        ("expand_engram_view", "Expand Engram View", expand_engram_view),
    ):
        mcp.tool(
            name=name,
            title=title,
            tags={"brain", "engram", "view"},
            annotations={**annotations, "title": title},
        )(operation)


__all__ = [
    "ForgeEngramViewResponseTooLargeError",
    "ForgeEngramViewUnavailableError",
    "expand_engram_view",
    "focus_engram_view",
    "get_engram_view",
    "read_engram_view_resource",
    "register",
]

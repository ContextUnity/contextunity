"""Bounded MCP callers for Brain-owned consolidation triggers and explanations."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from contextunity.core import BrainClient
from contextunity.core.consolidation import (
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunExplanation,
)
from contextunity.core.exceptions import register_error
from fastmcp import FastMCP
from pydantic import BaseModel, BeforeValidator

from contextunity.forge.lab.brain_client import (
    bounded_mcp_brain_interaction,
    brain_client_from_operator_bearer,
)
from contextunity.forge.lab.core.exceptions import ContextForgeLabError

_MAX_RESPONSE_BYTES = 96 * 1024


@register_error("FORGE_CONSOLIDATION_UNAVAILABLE")
class ForgeConsolidationUnavailableError(ContextForgeLabError):
    """The requested consolidation run is unavailable to the caller."""

    code = "FORGE_CONSOLIDATION_UNAVAILABLE"
    message = "Consolidation run unavailable or not found"
    retryable = False
    remedy = None


@register_error("FORGE_CONSOLIDATION_RESPONSE_TOO_LARGE")
class ForgeConsolidationResponseTooLargeError(ContextForgeLabError):
    """The canonical consolidation response exceeds the public MCP budget."""

    code = "FORGE_CONSOLIDATION_RESPONSE_TOO_LARGE"
    message = "Consolidation response exceeds the Forge MCP response budget"
    retryable = False
    remedy = None


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    client = brain_client_from_operator_bearer(label="consolidation")
    try:
        yield client
    finally:
        await client.close()


def _bounded(response: BaseModel) -> None:
    if len(response.model_dump_json().encode("utf-8")) > _MAX_RESPONSE_BYTES:
        raise ForgeConsolidationResponseTooLargeError()


async def start_consolidation(
    request: Annotated[ConsolidationRequest, BeforeValidator(ConsolidationRequest.model_validate)],
) -> ConsolidationRun:
    """Create or resume one canonical run; Brain requires brain:write and admin:write."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        run = await brain.start_consolidation(request)
    _bounded(run)
    return run


async def get_consolidation_run(run_id: UUID) -> ConsolidationRunExplanation:
    """Read one canonical redacted run status without dispatching or resuming work."""
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        explanation = await brain.get_consolidation_run(run_id)
    if explanation is None:
        raise ForgeConsolidationUnavailableError()
    _bounded(explanation)
    return explanation


async def explain_consolidation_run(run_id: UUID) -> ConsolidationRunExplanation:
    """Read one canonical redacted run explanation without dispatching or resuming work."""
    return await get_consolidation_run(run_id)


def register(mcp: FastMCP) -> None:
    """Register one consolidation trigger and two side-effect-free run reads."""
    for name, title, operation, read_only in (
        ("start_consolidation", "Trigger Consolidation", start_consolidation, False),
        ("get_consolidation_run", "Read Consolidation Status", get_consolidation_run, True),
        ("explain_consolidation_run", "Explain Consolidation Run", explain_consolidation_run, True),
    ):
        mcp.tool(
            name=name,
            title=title,
            tags={"brain", "consolidation"},
            annotations={
                "title": title,
                "readOnlyHint": read_only,
                "destructiveHint": not read_only,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        )(operation)


__all__ = [
    "ForgeConsolidationResponseTooLargeError",
    "ForgeConsolidationUnavailableError",
    "explain_consolidation_run",
    "get_consolidation_run",
    "register",
    "start_consolidation",
]

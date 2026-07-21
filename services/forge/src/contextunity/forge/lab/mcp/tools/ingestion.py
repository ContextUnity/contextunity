"""CLI-owned helpers for bounded documentation ingestion and maintenance."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import TypedDict

from contextunity.core import BrainClient
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.tenant_policy import resolve_documentation_tenant

from contextunity.forge.config import get_config
from contextunity.forge.documentation.sources import (
    SERVICES,
    DiscoveredDoc,
    discover_docs,
)
from contextunity.forge.lab.brain_client import (
    brain_client_from_operator_bearer,
    require_system_operator,
)
from contextunity.forge.lab.mcp.tools.docs_staleness import StaleDocResult, check_index_staleness

logger = get_contextunit_logger(__name__)


class DocSourceResult(TypedDict):
    source_path: str
    doc_type: str
    service: str


class CleanupResult(TypedDict):
    dry_run: bool
    would_delete: int
    stale: list[StaleDocResult]


def discover_docs_for_refresh(
    service_filter: str | None = None,
    paths: list[str] | None = None,
) -> list[DiscoveredDoc]:
    """Find Markdown under explicitly configured or requested workspace roots."""
    config = get_config()
    return discover_docs(
        workspace_path=config.workspace_path,
        monorepo_path=config.monorepo_path,
        librarian_roots=config.librarian_roots,
        service_filter=service_filter,
        paths=paths,
    )


@asynccontextmanager
async def open_brain_for_refresh() -> AsyncGenerator[BrainClient]:
    """Open a Brain client bound to the bearer of this MCP tool call."""
    client = brain_client_from_operator_bearer(label="ingestion")
    require_system_operator(client)
    try:
        yield client
    finally:
        await client.close()


def documentation_tenant() -> str:
    """Resolve the configured documentation tenant through core policy."""
    configured = get_config().brain_tenant
    resolved = resolve_documentation_tenant(configured)
    if resolved != configured:
        logger.warning(
            "Unsupported documentation tenant %r; using safe fallback %r",
            configured,
            resolved,
        )
    return resolved


def list_doc_sources(paths: list[str] | None = None) -> list[DocSourceResult]:
    """Preview bounded Markdown sources selected by explicit or configured roots."""
    return [
        DocSourceResult(
            source_path=doc["rel_path"],
            doc_type=doc["doc_type"],
            service=doc["service"],
        )
        for doc in discover_docs_for_refresh(paths=paths)
    ]


async def check_staleness() -> list[StaleDocResult]:
    """Compare indexed docs with bounded filesystem sources."""
    async with open_brain_for_refresh() as brain:
        return await _check_staleness_impl(brain)


async def cleanup_stale(dry_run: bool = True) -> CleanupResult:
    """Report stale docs; reject deletion until Brain owns that contract."""
    async with open_brain_for_refresh() as brain:
        stale_items = await _check_staleness_impl(brain)
    if dry_run:
        return {"dry_run": True, "would_delete": len(stale_items), "stale": list(stale_items)}

    from contextunity.core.exceptions import ConfigurationError

    raise ConfigurationError(
        "cleanup_stale requires a Brain delete contract; run with dry_run=true until that "
        "separately authorized destructive surface is implemented"
    )


async def _check_staleness_impl(brain: BrainClient) -> list[StaleDocResult]:
    """Shared staleness implementation retained as a focused test seam."""
    config = get_config()
    return await check_index_staleness(
        brain,
        tenant=documentation_tenant(),
        monorepo_path=config.monorepo_path,
        workspace_path=config.workspace_path,
    )


__all__ = [
    "SERVICES",
    "check_staleness",
    "cleanup_stale",
    "discover_docs_for_refresh",
    "documentation_tenant",
    "list_doc_sources",
    "open_brain_for_refresh",
]

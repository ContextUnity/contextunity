"""Documentation maintenance application services independent of MCP adapters."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core import BrainClient
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.tenant_policy import DOC_TENANT_ID

from contextunity.forge.config import get_config
from contextunity.forge.lab.brain_client import (
    brain_client_from_operator_bearer,
    require_system_operator,
)

from .sources import SERVICES, DiscoveredDoc, discover_docs

logger = get_contextunit_logger(__name__)


def discover_docs_for_refresh(
    service_filter: str | None = None,
    paths: list[str] | None = None,
) -> list[DiscoveredDoc]:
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
    client = brain_client_from_operator_bearer(label="documentation")
    require_system_operator(client)
    try:
        yield client
    finally:
        await client.close()


def documentation_tenant() -> str:
    """Return the exact production documentation tenant or fail closed."""
    configured = get_config().brain_tenant
    if configured != DOC_TENANT_ID:
        raise ConfigurationError(message="Documentation tenant must be _doc")
    return DOC_TENANT_ID


__all__ = [
    "SERVICES",
    "discover_docs_for_refresh",
    "documentation_tenant",
    "get_config",
    "open_brain_for_refresh",
]

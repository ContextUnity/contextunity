"""Documentation maintenance application services independent of MCP adapters."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core import BrainClient
from contextunity.core.config import read_credential
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.permissions import Permissions
from contextunity.core.tenant_policy import DOC_TENANT_ID
from contextunity.core.tokens import PlatformBound, ProjectBound

from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
from contextunity.forge.config import get_config
from contextunity.forge.lab.brain_client import OperatorBrainClient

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
    config = get_config()
    bearer = read_credential("forge_docs_service_bearer")
    if not bearer:
        raise ConfigurationError(
            "Documentation worker requires forge_docs_service_bearer",
            code="CONFIGURATION_ERROR",
        )
    token = resolve_context_token_from_bearer(bearer, config)
    if token is None:
        raise ConfigurationError(
            "Documentation worker service bearer is invalid or expired",
            code="CONFIGURATION_ERROR",
        )
    expected_permissions = (Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE)
    expected_binding = PlatformBound() if config.local_mode else ProjectBound(config.project_id)
    if (
        token.permissions != expected_permissions
        or token.allowed_tenants != (DOC_TENANT_ID,)
        or token.user_id is not None
        or token.project_binding != expected_binding
    ):
        raise ConfigurationError(
            "Documentation worker service bearer exceeds or misses its authority",
            code="CONFIGURATION_ERROR",
        )
    client = OperatorBrainClient(
        host=config.brain_url,
        token=token,
        bearer=bearer,
    )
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

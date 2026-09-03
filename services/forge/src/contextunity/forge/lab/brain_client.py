"""Shared BrainClient factory using the operator bearer."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Final, override

from contextunity.core import BrainClient, ContextToken, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import GrpcMetadata

from contextunity.forge.auth.operator_bearer import (
    resolve_context_token_from_bearer,
    resolve_operator_bearer_string,
)
from contextunity.forge.config import get_config
from contextunity.forge.lab.core.exceptions import ForgeBrainDependencyTimeoutError

logger = get_contextunit_logger(__name__)
_MCP_BRAIN_INTERACTION_TIMEOUT_SECONDS: Final = 25.0


class OperatorBrainClient(BrainClient):
    """Brain SDK client that forwards an already verified operator bearer."""

    def __init__(self, *, host: str, token: ContextToken, bearer: str) -> None:
        super().__init__(host=host, token=token)
        self._operator_bearer = bearer

    @override
    def _get_metadata(self) -> GrpcMetadata:
        return (("authorization", f"Bearer {self._operator_bearer}"),)


def brain_client_from_operator_bearer(*, label: str = "forge") -> BrainClient:
    """Build BrainClient using CU_FORGE_BOOTSTRAP_BEARER / request bearer."""
    config = get_config()
    bearer = resolve_operator_bearer_string()
    if not bearer:
        raise ConfigurationError(
            "Brain tools require CU_FORGE_BOOTSTRAP_BEARER or CU_FORGE_MCP_BEARER",
            code="CONFIGURATION_ERROR",
        )
    token = resolve_context_token_from_bearer(bearer, config)
    if token is None:
        raise ConfigurationError(
            "Operator bearer could not be parsed",
            code="CONFIGURATION_ERROR",
        )
    logger.info("BrainClient (%s) → %s", label, config.brain_url or "localhost:50051")
    return OperatorBrainClient(
        host=config.brain_url,
        token=token,
        bearer=bearer,
    )


@asynccontextmanager
async def bounded_mcp_brain_interaction(client: BrainClient) -> AsyncGenerator[None]:
    """Bound a complete MCP Brain interaction and close its client on interruption."""
    try:
        async with asyncio.timeout(_MCP_BRAIN_INTERACTION_TIMEOUT_SECONDS):
            yield
    except TimeoutError as error:
        await client.close()
        raise ForgeBrainDependencyTimeoutError() from error
    except asyncio.CancelledError:
        await client.close()
        raise


def require_system_operator(brain: BrainClient) -> None:
    """Reject user-bound credentials for the shared documentation tenant."""
    token = getattr(brain, "token", None)
    user_id = getattr(token, "user_id", None)
    if isinstance(user_id, str) and user_id:
        raise ConfigurationError(
            "Shared documentation tools require a system operator token without user_id; "
            "run `contextunity local auth login` for local development",
            code="CONFIGURATION_ERROR",
        )


__all__ = [
    "OperatorBrainClient",
    "bounded_mcp_brain_interaction",
    "brain_client_from_operator_bearer",
    "require_system_operator",
]

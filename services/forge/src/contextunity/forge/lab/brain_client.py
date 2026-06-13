"""Shared BrainClient factory using the operator bearer."""

from __future__ import annotations

from contextunity.core import BrainClient, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.auth.operator_bearer import (
    resolve_context_token_from_bearer,
    resolve_operator_bearer_string,
)
from contextunity.forge.config import get_config

logger = get_contextunit_logger(__name__)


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
    return BrainClient(
        tenant_id=None,
        host=config.brain_url,
        token=token,
    )

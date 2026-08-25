"""Local `_doc` embedding consumer owned by the sanitized MCP worker process."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.payload import get_str

if TYPE_CHECKING:
    from contextunity.forge.lab.brain_client import OperatorBrainClient
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext


_DOC_TENANT = "_doc"
_IDLE_SECONDS = 0.25


def _brain_client(
    host: str | None = None,
    *,
    service_bearer: str,
) -> OperatorBrainClient:
    """Create a Brain client only for the exact bounded docs-writer role."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.activation import activate_local_service_config
    from contextunity.core.permissions import FORGE_DOCS_WRITER_AGENT_ID, brain_caller_permissions
    from contextunity.core.token_utils import parse_token_string
    from contextunity.core.tokens import PlatformBound
    from contextunity.forge.lab.brain_client import OperatorBrainClient

    bearer = service_bearer.strip()
    if not bearer:
        raise ConfigurationError("Local MCP embedding runtime requires its service bearer")
    activate_local_service_config("forge")
    token = parse_token_string(bearer)
    if token is None:
        raise ConfigurationError("Local MCP embedding service bearer could not be parsed")
    if token.is_expired():
        raise ConfigurationError("Local MCP embedding service bearer is expired")
    if (
        token.permissions != brain_caller_permissions("forge_docs_writer")
        or token.allowed_tenants != (_DOC_TENANT,)
        or token.user_id is not None
        or not isinstance(token.project_binding, PlatformBound)
        or token.agent_id != FORGE_DOCS_WRITER_AGENT_ID
    ):
        raise ConfigurationError("Local MCP embedding service bearer is not the exact Forge docs writer")
    return OperatorBrainClient(
        host=host or get_cli_config().brain_url,
        token=token,
        bearer=bearer,
    )


def _background_writer_guard(
    context: LocalMcpWriteContractContext | None,
) -> Callable[[], bool] | None:
    """Build a five-second lease/source guard only for managed local MCP writers."""
    from contextunity.cli.local.write_contract_guard import LocalMcpBackgroundWriterGuard
    from contextunity.forge.mcp.write_contract import (
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    expected_contract = require_local_mcp_write_contract(context)
    if expected_contract is None:
        return None

    def _contract_check() -> str:
        current = require_local_mcp_write_contract(context)
        if current is None:
            raise McpWriteContractUnavailableError()
        return current

    guard = LocalMcpBackgroundWriterGuard(
        expected_contract,
        contract_check=_contract_check,
    )
    if not guard():
        raise McpWriteContractUnavailableError()
    return guard


async def run_doc_embedding_loop(
    *,
    brain_url: str | None = None,
    stop_requested: Callable[[], bool] | None = None,
    on_ready: Callable[[], None] | None = None,
    service_bearer: str,
    write_contract_context: LocalMcpWriteContractContext | None = None,
) -> None:
    """Drain Brain-owned `_doc` embedding jobs until the MCP lifecycle stops."""
    active_guard = _background_writer_guard(write_contract_context)
    should_stop = stop_requested or (lambda: False)
    brain = _brain_client(brain_url, service_bearer=service_bearer)
    try:
        capability = await brain.get_embedding_capability(tenant_id=_DOC_TENANT)
        if get_str(capability, "status") != "ready":
            if on_ready is not None:
                on_ready()
            while not should_stop():
                await asyncio.sleep(_IDLE_SECONDS)
            return
        if on_ready is not None:
            on_ready()

        while not should_stop():
            from contextunity.worker.jobs.embedding_enrichment_runtime import (
                run_embedding_enrichment,
                workflow_request_for_tenant,
            )

            result = await run_embedding_enrichment(
                workflow_request_for_tenant(_DOC_TENANT),
                brain=brain,
                active_guard=active_guard,
            )
            if result.status != "completed":
                raise ConfigurationError(
                    f"Local MCP document embedding consumer rejected: {result.reason or result.status}"
                )
            if result.claimed == 0:
                await asyncio.sleep(_IDLE_SECONDS)
    finally:
        await brain.close()


__all__ = ["run_doc_embedding_loop"]

"""Signed operator bearer contracts across the Forge-to-Brain gRPC boundary."""

from __future__ import annotations

import pytest
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.permissions import brain_caller_permissions
from contextunity.core.tenant_policy import DOC_TENANT_ID
from contextunity.forge.config import ForgeConfig, reset_config, set_config

from services.forge.tests.support.operator_client_grpc import operator_client_grpc_server

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.asyncio
async def test_local_docs_reader_forwards_configured_signed_bearer_and_narrows_doc_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.forge_credentials import mint_local_forge_docs_read_bearer
    from contextunity.forge.lab import brain_client

    platform_secret = "local-reader-platform-secret"
    reader_bearer = mint_local_forge_docs_read_bearer(platform_secret=platform_secret)
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", reader_bearer)
    async with operator_client_grpc_server(
        platform_secret=platform_secret,
        prompt_lookup={},
    ) as (address, server):
        set_config(
            ForgeConfig(
                local_mode=True,
                brain_url=address,
                security=SharedSecurityConfig(platform_secret=platform_secret),
            )
        )
        try:
            client = brain_client.brain_client_from_operator_bearer(label="docs-read")
            try:
                assert await client.query_cells(tenant_id=DOC_TENANT_ID) == [{}]
            finally:
                await client.close()
        finally:
            reset_config()

    request = server.brain_requests[0]
    assert request.bearer == reader_bearer
    assert request.payload["tenant_id"] == DOC_TENANT_ID
    assert request.token.allowed_tenants == (DOC_TENANT_ID,)
    assert request.token.permissions == brain_caller_permissions("forge_docs_reader")

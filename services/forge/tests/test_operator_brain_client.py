"""Operator bearer forwarding across the Forge-to-Brain boundary."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.tokens import ContextToken


@pytest.mark.asyncio
async def test_factory_forwards_verified_bearer_without_resigning(monkeypatch) -> None:
    from contextunity.forge.lab import brain_client

    token = ContextToken(token_id="operator", permissions=("admin:read",))
    monkeypatch.setattr(
        brain_client,
        "get_config",
        lambda: SimpleNamespace(brain_url="brain:50051"),
    )
    monkeypatch.setattr(brain_client, "resolve_operator_bearer_string", lambda: "signed-wire-token")
    monkeypatch.setattr(
        brain_client,
        "resolve_context_token_from_bearer",
        lambda _bearer, _config: token,
    )

    client = brain_client.brain_client_from_operator_bearer(label="test")

    try:
        assert client._get_metadata() == (("authorization", "Bearer signed-wire-token"),)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_local_docs_reader_uses_canonical_mcp_bearer_without_platform_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.forge_credentials import mint_local_forge_docs_read_bearer
    from contextunity.core.permissions import brain_caller_permissions

    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.lab import brain_client

    platform_secret = "local-reader-platform-secret"
    reader_bearer = mint_local_forge_docs_read_bearer(platform_secret=platform_secret)
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", reader_bearer)
    monkeypatch.setattr(
        brain_client,
        "get_config",
        lambda: ForgeConfig(
            local_mode=True,
            brain_url="brain:50051",
            security=SharedSecurityConfig(platform_secret=platform_secret),
        ),
    )

    client = brain_client.brain_client_from_operator_bearer(label="docs-read")

    try:
        assert client.token is not None
        assert client.token.permissions == brain_caller_permissions("forge_docs_reader")
        assert client.token.allowed_tenants == ("_doc",)
        assert client._get_metadata() == (("authorization", f"Bearer {reader_bearer}"),)
    finally:
        await client.close()

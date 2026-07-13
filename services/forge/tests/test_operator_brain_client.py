"""Operator bearer forwarding across the Forge-to-Brain boundary."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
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

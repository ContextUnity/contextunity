"""Real Router gRPC contracts for Forge's prompt-owner client."""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import PlatformBound, TokenBuilder
from contextunity.forge.data import prompt_owner_client

from tests.integration_inproc.forge.operator_client_grpc import operator_client_grpc_server

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_SECRET = "prompt-owner-client-test-secret"
_TENANT_ID = "tenant-a"
_PROJECT_ID = "project-1"
_PROMPT_REF = "prompts/planner.yaml"
_PROMPT_VERSION = "sha256:abc"


def _signed_operator_bearer(*, permissions: tuple[str, ...] | None = None) -> str:
    exact_permissions = permissions or (
        Permissions.ROUTER_INTROSPECT,
        Permissions.introspect(_PROJECT_ID),
    )
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=exact_permissions,
        project_binding=PlatformBound(),
        allowed_tenants=(_TENANT_ID,),
        user_id="operator",
        ttl_s=60.0,
    )
    return serialize_token(token, backend=HmacBackend("platform", _PLATFORM_SECRET))


@pytest.mark.asyncio
async def test_lookup_forwards_four_part_scope_and_signed_operator_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer = _signed_operator_bearer()
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    async with operator_client_grpc_server(
        platform_secret=_PLATFORM_SECRET,
        prompt_lookup={
            "status": "resolved",
            "prompt_ref": _PROMPT_REF,
            "prompt_version": _PROMPT_VERSION,
            "content": "full registered prompt",
        },
    ) as (address, server):
        client = prompt_owner_client.RouterPromptOwnerClient(address)
        try:
            result = await client.lookup_system_prompt(
                tenant_id=_TENANT_ID,
                project_id=_PROJECT_ID,
                prompt_ref=_PROMPT_REF,
                prompt_version=_PROMPT_VERSION,
            )
        finally:
            await client.close()

    assert result.status == "resolved"
    assert result.content == "full registered prompt"
    assert server.router_requests[0].payload == {
        "tenant_id": _TENANT_ID,
        "project_id": _PROJECT_ID,
        "prompt_ref": _PROMPT_REF,
        "prompt_version": _PROMPT_VERSION,
    }
    assert server.router_requests[0].bearer == bearer
    assert server.router_requests[0].token.allowed_tenants == (_TENANT_ID,)
    assert server.router_requests[0].token.permissions == (
        Permissions.ROUTER_INTROSPECT,
        Permissions.introspect(_PROJECT_ID),
    )


@pytest.mark.asyncio
async def test_lookup_downgrades_a_resolved_different_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer = _signed_operator_bearer()
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    async with operator_client_grpc_server(
        platform_secret=_PLATFORM_SECRET,
        prompt_lookup={
            "status": "resolved",
            "prompt_ref": _PROMPT_REF,
            "prompt_version": "sha256:stale",
            "content": "wrong version content",
        },
    ) as (address, _server):
        client = prompt_owner_client.RouterPromptOwnerClient(address)
        try:
            result = await client.lookup_system_prompt(
                tenant_id=_TENANT_ID,
                project_id=_PROJECT_ID,
                prompt_ref=_PROMPT_REF,
                prompt_version=_PROMPT_VERSION,
            )
        finally:
            await client.close()

    assert result.status == "version_mismatch"
    assert result.content == ""


@pytest.mark.asyncio
async def test_lookup_rejects_bearer_without_project_introspection_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer = _signed_operator_bearer(permissions=(Permissions.ROUTER_INTROSPECT,))
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    async with operator_client_grpc_server(
        platform_secret=_PLATFORM_SECRET,
        prompt_lookup={},
    ) as (address, server):
        client = prompt_owner_client.RouterPromptOwnerClient(address)
        try:
            result = await client.lookup_system_prompt(
                tenant_id=_TENANT_ID,
                project_id=_PROJECT_ID,
                prompt_ref=_PROMPT_REF,
                prompt_version=_PROMPT_VERSION,
            )
        finally:
            await client.close()

    assert result.status == "unauthorized"
    assert server.router_requests[0].token.permissions == (Permissions.ROUTER_INTROSPECT,)


@pytest.mark.asyncio
async def test_lookup_without_active_bearer_fails_closed_before_router_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    async with operator_client_grpc_server(
        platform_secret=_PLATFORM_SECRET,
        prompt_lookup={},
    ) as (address, server):
        client = prompt_owner_client.RouterPromptOwnerClient(address)
        try:
            result = await client.lookup_system_prompt(
                tenant_id=_TENANT_ID,
                project_id=_PROJECT_ID,
                prompt_ref=_PROMPT_REF,
                prompt_version=_PROMPT_VERSION,
            )
        finally:
            await client.close()

    assert result.status == "unauthorized"
    assert server.router_requests == []

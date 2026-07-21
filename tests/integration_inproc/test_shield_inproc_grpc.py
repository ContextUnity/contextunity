"""In-process Shield: real SDK → real interceptor → firewall."""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.inproc


async def _mint_session(shield_grpc_addr: str, *, permissions: tuple[str, ...]) -> str:
    from contextunity.core import TokenBuilder
    from contextunity.core.signing import HmacBackend
    from contextunity.core.signing.shield_client import request_session_token

    requested = TokenBuilder().mint_root(user_ctx={}, permissions=permissions, ttl_s=3600.0)
    bearer, _kid, _expires_at = await asyncio.to_thread(
        request_session_token,
        "test-project",
        shield_grpc_addr,
        HmacBackend("test-project", "test-secret-1234"),
        None,
        requested,
    )
    return bearer


@pytest.mark.asyncio
async def test_scan_roundtrip_allowed(shield_grpc_addr: str):
    from contextunity.core import ShieldClient
    from contextunity.core.permissions import Permissions

    bearer = await _mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_CHECK,))
    async with ShieldClient(host=shield_grpc_addr, token=lambda: bearer) as client:
        result = await client.scan(content="hello from inproc tests", categories=[])
    assert "allowed" in result
    assert result["allowed"] is True


@pytest.mark.asyncio
async def test_scan_permission_denied(shield_grpc_addr: str):
    from contextunity.core import ShieldClient
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.permissions import Permissions

    bearer = await _mint_session(shield_grpc_addr, permissions=(Permissions.BRAIN_READ,))
    async with ShieldClient(host=shield_grpc_addr, token=lambda: bearer) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.scan(content="x", categories=[])
    assert "PERMISSION_DENIED" in str(exc.value)

"""In-process Shield: real SDK → real interceptor → firewall."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_scan_roundtrip_allowed(shield_grpc_addr: str, shield_token: ContextToken):
    from contextunity.core import ShieldClient

    async with ShieldClient(host=shield_grpc_addr, token=shield_token) as client:
        result = await client.scan(content="hello from inproc tests", categories=[])
    assert "allowed" in result
    assert result["allowed"] is True


@pytest.mark.asyncio
async def test_scan_permission_denied(shield_grpc_addr: str, deny_token_no_service_perms: ContextToken):
    from contextunity.core import ShieldClient
    from contextunity.core.exceptions import PlatformServiceError

    async with ShieldClient(host=shield_grpc_addr, token=deny_token_no_service_perms) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.scan(content="x", categories=[])
    assert "PERMISSION_DENIED" in str(exc.value)

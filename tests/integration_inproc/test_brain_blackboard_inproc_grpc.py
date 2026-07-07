"""In-process Brain Blackboard: real SDK → real interceptor → real SQLite storage.

Proves the full Blackboard contract-parity chain without mocks:
brain.proto -> payload model -> handler -> storage -> BrainClient SDK -> real gRPC call.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_write_then_read_roundtrip(brain_grpc_addr: str, memory_token: ContextToken):
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    written = await client.write_blackboard(
        tenant_id="tenant-a",
        scope_path="tenantA.inproc.step1",
        content={"hello": "world"},
        ttl_seconds=None,
    )
    assert written.get("id")
    assert written.get("scope_path") == "tenantA.inproc.step1"
    assert written.get("created_at")

    read = await client.read_blackboard(ids=[str(written["id"])], tenant_id="tenant-a")
    records = read.get("records")
    assert isinstance(records, list)
    assert len(records) == 1
    assert records[0]["id"] == written["id"]
    assert records[0]["content"] == {"hello": "world"}
    await client.channel.close()


@pytest.mark.asyncio
async def test_read_excludes_other_tenant(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    memory_token_other_tenant: ContextToken,
):
    from contextunity.core.sdk import BrainClient

    writer = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    written = await writer.write_blackboard(
        tenant_id="tenant-a",
        scope_path="tenantA.inproc.secret",
        content={"classified": True},
    )
    await writer.channel.close()

    reader = BrainClient(host=brain_grpc_addr, token=memory_token_other_tenant, tenant_id="tenant-b")
    read = await reader.read_blackboard(ids=[str(written["id"])], tenant_id="tenant-b")
    assert read.get("records") == []
    await reader.channel.close()


@pytest.mark.asyncio
async def test_write_permission_denied(brain_grpc_addr: str, deny_token_no_service_perms: ContextToken):
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=deny_token_no_service_perms)
    with pytest.raises(PlatformServiceError) as exc:
        await client.write_blackboard(tenant_id="tenant-a", scope_path="tenantA.denied", content={})
    assert "PERMISSION_DENIED" in str(exc.value)
    await client.channel.close()

"""In-process Brain Blackboard: real SDK → interceptor → SQLite via grpc.aio."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.payload import get_dict_list, get_json_dict, get_str

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_write_then_read_roundtrip(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    async with BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a") as client:
        written = await client.write_blackboard(
            tenant_id="tenant-a",
            scope_path="tenantA.inproc.step1",
            content={"hello": "world"},
            ttl_seconds=None,
        )
        record_id = get_str(written, "id")
        assert record_id
        assert get_str(written, "scope_path") == "tenantA.inproc.step1"
        assert get_str(written, "created_at")

        read = await client.read_blackboard(ids=[record_id], tenant_id="tenant-a")
        records = get_dict_list(read, "records")
        assert len(records) == 1
        assert get_str(records[0], "id") == record_id
        assert get_json_dict(records[0], "content") == {"hello": "world"}


@pytest.mark.asyncio
async def test_read_excludes_other_tenant(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    memory_token_other_tenant: ContextToken,
) -> None:
    async with BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a") as writer:
        written = await writer.write_blackboard(
            tenant_id="tenant-a",
            scope_path="tenantA.inproc.secret",
            content={"classified": True},
        )

    async with BrainClient(host=brain_grpc_addr, token=memory_token_other_tenant, tenant_id="tenant-b") as reader:
        read = await reader.read_blackboard(ids=[get_str(written, "id")], tenant_id="tenant-b")
        assert get_dict_list(read, "records") == []


@pytest.mark.asyncio
async def test_write_permission_denied(brain_grpc_addr: str, deny_token_no_service_perms: ContextToken) -> None:
    async with BrainClient(host=brain_grpc_addr, token=deny_token_no_service_perms) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.write_blackboard(
                tenant_id="tenant-a",
                scope_path="tenantA.denied",
                content={},
            )
        public_error = str(exc.value)
        assert "PERMISSION_DENIED" in public_error
        assert get_str(exc.value.details, "upstream_service") == "Brain"
        assert get_str(exc.value.details, "upstream_rpc") == "WriteBlackboard"

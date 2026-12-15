"""In-process Brain Blackboard: real SDK → interceptor → in-memory SQLite via BrainHarness."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.payload import get_dict_list, get_json_dict, get_str

from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_write_then_read_roundtrip() -> None:
    async with BrainHarness() as harness:
        async with harness.client(tenant="tenant-a", role="memory") as client:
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
async def test_read_excludes_other_tenant() -> None:
    async with BrainHarness() as harness:
        async with harness.client(tenant="tenant-a", role="writer") as writer:
            written = await writer.write_blackboard(
                tenant_id="tenant-a",
                scope_path="tenantA.inproc.secret",
                content={"classified": True},
            )

        async with harness.client(tenant="tenant-b", role="reader") as reader:
            read = await reader.read_blackboard(ids=[get_str(written, "id")], tenant_id="tenant-b")
            assert get_dict_list(read, "records") == []


@pytest.mark.asyncio
async def test_write_permission_denied() -> None:
    async with BrainHarness() as harness:
        async with harness.client(tenant=None, role="denied") as client:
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


@pytest.mark.asyncio
async def test_harness_in_memory_lifecycle_recording_and_trace_delegation() -> None:
    async with BrainHarness() as harness:
        storage = harness.storage
        assert not storage.db_path.exists()
        async with harness.client(tenant="tenant-a", role="writer") as writer:
            written = await writer.write_blackboard(
                tenant_id="tenant-a",
                scope_path="tenantA.inproc.lifecycle",
                content={"ok": True},
            )
        assert any(method.endswith("/WriteBlackboard") for method in harness.recorded_methods)
        assert get_str(written, "id")
        trace = harness.terminal_trace(tenant_id="tenant-a", user_id="user-a", status="succeeded")
        assert trace["tenant_id"] == "tenant-a"
        artifact_trace = harness.terminal_trace_with_artifact_user(
            tenant_id="tenant-a",
            trace_user_id="user-a",
            artifact_user_id="user-b",
        )
        assert artifact_trace["user_id"] == "user-a"

    with pytest.raises(RuntimeError, match="closed"):
        storage.get_sqlite_connection()

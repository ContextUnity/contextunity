"""GetTraces contracts through the authenticated Brain RPC seam."""

from __future__ import annotations

import grpc
import pytest
from contextunity.brain.payloads.trace_queries import GET_TRACES_MAX_LIMIT
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.narrowing import as_json_dict
from contextunity.core.permissions import Permissions

from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def test_trace_client_returns_only_requested_current_page() -> None:
    async with BrainHarness() as harness:
        async with harness.client(
            permissions=(Permissions.TRACE_WRITE, Permissions.TRACE_READ), project_id="platform"
        ) as client:
            for agent_id in ("agent-1", "agent-2"):
                trace = harness.terminal_trace(
                    tenant_id="tenant-a",
                    user_id="user-a",
                    status="succeeded",
                    agent_id=agent_id,
                    project_id="platform",
                )
                await client.finalize_execution_trace(terminal_trace=trace)
            page = await client.get_traces(tenant_id="tenant-a", user_id="user-a", limit=1)
    assert len(page) == 1
    assert page[0].get("user_id") == "user-a"


async def test_trace_client_rejects_user_spoof_without_disclosure() -> None:
    async with BrainHarness() as harness:
        await harness.storage.finalize_execution_trace(
            terminal_trace=as_json_dict(
                harness.terminal_trace(tenant_id="tenant-a", user_id="user-a", status="succeeded")
            )
        )
        async with harness.client(permissions=(Permissions.TRACE_READ,), user_id="user-b") as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.get_traces(tenant_id="tenant-a", user_id="user-a", limit=1)


@pytest.mark.parametrize("limit", (0, -1, GET_TRACES_MAX_LIMIT + 1))
async def test_trace_generated_stub_rejects_malformed_limit_before_streaming(limit: int) -> None:
    async with BrainHarness() as harness, harness.stub() as stub:
        request = ContextUnit(payload={"tenant_id": "tenant-a", "user_id": "user-a", "limit": limit})
        reader = harness.token(permissions=(Permissions.TRACE_READ,))
        with pytest.raises(grpc.aio.AioRpcError) as error:
            async for response in stub.GetTraces(
                request.to_protobuf(contextunit_pb2), metadata=harness.metadata(reader)
            ):
                raise AssertionError(f"unexpected response: {response}")
        assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        assert await harness.storage.get_traces(tenant_id="tenant-a", user_id="user-a") == []

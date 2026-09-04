"""In-process Worker: real SDK → real interceptor → mock engine."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, WorkerClient
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.payload import get_str

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.asyncio
async def test_start_workflow_roundtrip(worker_grpc_addr: str, worker_token: ContextToken) -> None:
    client = WorkerClient(host=worker_grpc_addr, token=worker_token)
    try:
        out = await client.start_workflow(
            workflow_type="sync",
            args=[],
        )
        assert get_str(out, "status") == "started"
        assert get_str(out, "workflow_id") == "wf-inproc"
    finally:
        await client.channel.close()


@pytest.mark.asyncio
async def test_start_workflow_permission_denied(
    worker_grpc_addr: str, deny_token_no_service_perms: ContextToken
) -> None:
    client = WorkerClient(host=worker_grpc_addr, token=deny_token_no_service_perms)
    try:
        with pytest.raises(PlatformServiceError) as exc:
            await client.start_workflow(workflow_type="sync", args=[])
        assert "PERMISSION_DENIED" in str(exc.value)
    finally:
        await client.channel.close()

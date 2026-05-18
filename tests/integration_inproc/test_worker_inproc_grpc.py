"""In-process Worker: real SDK → real interceptor → mock engine."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, ContextUnit

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_start_workflow_roundtrip(worker_grpc_addr: str, worker_token: ContextToken):
    from contextunity.core import WorkerClient

    client = WorkerClient(host=worker_grpc_addr, token=worker_token)
    unit = ContextUnit(
        payload={
            "workflow_type": "sync",
            "tenant_id": "tenant-a",
            "args": [],
        },
    )
    out = await client.start_workflow(unit)
    assert out.payload.get("status") == "started"
    assert out.payload.get("workflow_id") == "wf-inproc"
    await client.channel.close()


@pytest.mark.asyncio
async def test_start_workflow_permission_denied(worker_grpc_addr: str, deny_token_no_service_perms: ContextToken):
    from contextunity.core import WorkerClient

    client = WorkerClient(host=worker_grpc_addr, token=deny_token_no_service_perms)
    unit = ContextUnit(
        payload={
            "workflow_type": "sync",
            "tenant_id": "tenant-a",
            "args": [],
        },
    )
    from contextunity.core.exceptions import PlatformServiceError

    with pytest.raises(PlatformServiceError) as exc:
        await client.start_workflow(unit)
    assert "PERMISSION_DENIED" in str(exc.value)
    await client.channel.close()

"""WorkerService tenant binding and RPC authorization through grpc.aio."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

import grpc
import pytest
from contextunity.core import TokenBuilder, WorkerClient
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions

from tests.integration_inproc.worker.recording_engine import (
    RecordingEngine,
    bound_token,
    worker_client,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_STARTED_FOR_TOKEN_TENANT: tuple[str, str, str, list[object], str] = (
    "MemorySynthesisWorkflow",
    "tenant-a",
    "memory-synthesis",
    [],
    "tenant-a:proj-a:",
)
_UNDISCLOSED_DENIAL_DETAILS = (
    "tenant-a",
    "tenant-b",
    Permissions.WORKER_EXECUTE,
    "tenant access denied",
    "missing permission",
)


async def _start_for_foreign_tenant(client: WorkerClient) -> object:
    return await client.start_workflow(
        workflow_type="MemorySynthesisWorkflow",
        args=[],
        task_queue="memory-synthesis",
        wire={"tenant_id": "tenant-b"},
    )


async def _status_without_tenant(client: WorkerClient) -> object:
    return await client.get_task_status("wf-1")


async def _status_of_foreign_project(client: WorkerClient) -> object:
    return await client.get_task_status("tenant-a:proj-b:wf-1")


async def _schedules_for_foreign_project(client: WorkerClient) -> object:
    return await client.register_schedules(project_id="proj-b", schedules=[])


_DENIED_BEFORE_ENGINE = (
    pytest.param(("tenant-a",), _start_for_foreign_tenant, id="mismatched-payload-tenant"),
    pytest.param((), _status_without_tenant, id="status-without-tenant"),
    pytest.param(("tenant-a",), _status_of_foreign_project, id="status-cross-project"),
    pytest.param(("tenant-a",), _schedules_for_foreign_project, id="schedules-cross-project"),
)


@pytest.fixture
def worker_engine() -> RecordingEngine:
    return RecordingEngine()


class TestWorkerServiceTenantBinding:
    @pytest.mark.asyncio
    async def test_start_workflow_validates_and_forwards_stable_workflow_identity(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
    ) -> None:
        """The public Worker boundary rejects malformed ids before engine dispatch."""
        identity = UUID("66666666-6666-4666-8666-666666666666")
        client = worker_client(worker_grpc_addr, bound_token(hmac_tokens))
        try:
            result = await client.start_workflow(
                workflow_type="MemorySynthesisWorkflow",
                args=[],
                workflow_identity=identity,
            )
            with pytest.raises(PlatformServiceError) as malformed:
                await client.start_workflow(
                    workflow_type="MemorySynthesisWorkflow",
                    args=[],
                    wire={"workflow_identity": 7},
                )
        finally:
            await client.channel.close()

        assert result == {"status": "started"}
        assert worker_engine.workflow_identities == [str(identity)]
        assert worker_engine.calls == ["start_workflow"]
        assert "INVALID_ARGUMENT" in str(malformed.value)

    @pytest.mark.asyncio
    async def test_start_workflow_propagates_token_tenant_and_denies_foreign_tenant_with_typed_grpc_error(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
    ) -> None:
        token = bound_token(hmac_tokens)
        client = worker_client(worker_grpc_addr, token)
        try:
            result = await client.start_workflow(
                workflow_type="MemorySynthesisWorkflow",
                args=[],
                task_queue="memory-synthesis",
                wire={"tenant_id": "tenant-a"},
            )
            with pytest.raises(PlatformServiceError) as caught:
                await client.start_workflow(
                    workflow_type="MemorySynthesisWorkflow",
                    args=[],
                    task_queue="memory-synthesis",
                    wire={"tenant_id": "tenant-b"},
                )
        finally:
            await client.channel.close()

        assert result == {"status": "started"}
        assert worker_engine.started == [_STARTED_FOR_TOKEN_TENANT]
        cause = caught.value.__cause__
        assert isinstance(cause, grpc.aio.AioRpcError)
        assert cause.code() is grpc.StatusCode.PERMISSION_DENIED
        details = cause.details()
        assert details == "[SECURITY_ERROR] Security request denied"
        assert not any(detail in details for detail in _UNDISCLOSED_DENIAL_DETAILS)
        assert cause.trailing_metadata() == (("error-code", "SECURITY_ERROR"),)

    @pytest.mark.asyncio
    async def test_execute_code_fails_closed_until_sandbox_is_available(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
    ) -> None:
        client = worker_client(worker_grpc_addr, bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.execute_code(code="return 1")
        finally:
            await client.channel.close()
        assert "FAILED_PRECONDITION" in str(exc.value) or "not available" in str(exc.value)
        assert worker_engine.calls == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tenants", "denied_call"), _DENIED_BEFORE_ENGINE)
    async def test_foreign_tenant_or_project_is_denied_before_engine(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
        tenants: tuple[str, ...],
        denied_call: Callable[[WorkerClient], Awaitable[object]],
    ) -> None:
        client = worker_client(worker_grpc_addr, bound_token(hmac_tokens, tenants=tenants))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await denied_call(client)
        finally:
            await client.channel.close()
        assert "PERMISSION_DENIED" in str(exc.value)
        assert worker_engine.calls == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("permissions", "rpc"),
        [
            ((Permissions.WORKER_READ,), "execute"),
            ((Permissions.WORKER_EXECUTE,), "read"),
        ],
    )
    async def test_permission_interceptor_denies_missing_execute_or_read_before_engine(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
        permissions: tuple[str, ...],
        rpc: str,
    ) -> None:
        client = worker_client(worker_grpc_addr, bound_token(hmac_tokens, permissions=permissions))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                if rpc == "execute":
                    await client.start_workflow(
                        workflow_type="MemorySynthesisWorkflow",
                        args=[],
                        wire={"tenant_id": "tenant-a"},
                    )
                else:
                    await client.get_task_status("tenant-a:proj-a:wf-1")
        finally:
            await client.channel.close()
        assert "PERMISSION_DENIED" in str(exc.value)
        assert worker_engine.calls == []

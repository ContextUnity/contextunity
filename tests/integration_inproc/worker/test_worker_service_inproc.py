"""WorkerService tenant binding and RPC authorization through grpc.aio."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import grpc
import pytest
from contextunity.core import (
    TokenBuilder,
    WorkerClient,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    worker_pb2_grpc,
)
from contextunity.core.authz.context import reset_auth_context
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.exceptions import WorkerScheduleBusyError
from contextunity.worker.engines.base import BaseTaskEngine
from contextunity.worker.schedules import ScheduleRegistrationMode

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_SECRET = "test-secret-1234"


class _RecordingEngine(BaseTaskEngine):
    def __init__(self) -> None:
        self.started: list[tuple[str, str, str, list[object], str]] = []
        self.workflow_identities: list[str | None] = []
        self.registered_schedules: list[tuple[str, str, list[ContextUnitPayload]]] = []
        self.registration_modes: list[ScheduleRegistrationMode] = []
        self.calls: list[str] = []

    async def start_workflow(
        self,
        unit: ContextUnit,
        workflow_type: str,
        tenant_id: str,
        task_queue: str,
        workflow_args: list[object],
        **kwargs: object,
    ) -> ContextUnitPayload:
        _ = unit
        resource_prefix = kwargs["resource_prefix"]
        assert isinstance(resource_prefix, str)
        workflow_identity = kwargs.get("workflow_identity")
        assert workflow_identity is None or isinstance(workflow_identity, str)
        self.calls.append("start_workflow")
        self.started.append((workflow_type, tenant_id, task_queue, workflow_args, resource_prefix))
        self.workflow_identities.append(workflow_identity)
        return {"status": "started"}

    async def get_task_status(self, workflow_id: str) -> ContextUnitPayload:
        _ = workflow_id
        self.calls.append("get_task_status")
        raise AssertionError("denied status requests must not reach the engine")

    async def register_schedules(
        self,
        project_id: str,
        tenant_id: str,
        schedules: list[ContextUnitPayload],
        mode: ScheduleRegistrationMode = ScheduleRegistrationMode.UPSERT,
    ) -> int:
        self.calls.append("register_schedules")
        self.registered_schedules.append((project_id, tenant_id, schedules))
        self.registration_modes.append(mode)
        return len(schedules)


@pytest.fixture
def worker_engine() -> _RecordingEngine:
    return _RecordingEngine()


@pytest.fixture
def hmac_tokens(monkeypatch: pytest.MonkeyPatch) -> Iterator[TokenBuilder]:
    reset_auth_context()
    reset_core_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", _SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    config = get_core_config()
    monkeypatch.setattr(config.security, "platform_secret", _SECRET)
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config, "shield_url", "")
    monkeypatch.setattr(config, "local_mode", True)
    monkeypatch.setattr(config.redis, "enabled", False)
    set_project_identity(project_id="proj-a", allowed_tenants=("tenant-a",))
    set_signing_backend(HmacBackend("proj-a", _SECRET))
    try:
        yield TokenBuilder()
    finally:
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()


def _bound_token(
    builder: TokenBuilder,
    *,
    tenants: tuple[str, ...] = ("tenant-a",),
    project_id: str = "proj-a",
    permissions: tuple[str, ...] = (Permissions.WORKER_EXECUTE, Permissions.WORKER_READ),
) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=tenants,
        project_binding=ProjectBound(project_id),
        ttl_s=3600.0,
    )


def _client(addr: str, token: ContextToken) -> WorkerClient:
    return WorkerClient(host=addr, token=token)


class TestWorkerServiceTenantBinding:
    @pytest.mark.asyncio
    async def test_start_workflow_validates_and_forwards_stable_workflow_identity(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        """The public Worker boundary rejects malformed ids before engine dispatch."""
        identity = UUID("66666666-6666-4666-8666-666666666666")
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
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
        worker_engine: _RecordingEngine,
    ) -> None:
        token = _bound_token(hmac_tokens)
        client = _client(worker_grpc_addr, token)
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
        assert worker_engine.started == [
            (
                "MemorySynthesisWorkflow",
                "tenant-a",
                "memory-synthesis",
                [],
                "tenant-a:proj-a:",
            )
        ]
        cause = caught.value.__cause__
        assert isinstance(cause, grpc.aio.AioRpcError)
        assert cause.code() is grpc.StatusCode.PERMISSION_DENIED
        details = cause.details()
        assert details == "[SECURITY_ERROR] Security request denied"
        assert not any(
            detail in details
            for detail in (
                "tenant-a",
                "tenant-b",
                Permissions.WORKER_EXECUTE,
                "tenant access denied",
                "missing permission",
            )
        )
        assert cause.trailing_metadata() == (("error-code", "SECURITY_ERROR"),)

    @pytest.mark.asyncio
    async def test_execute_code_fails_closed_until_sandbox_is_available(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.execute_code(code="return 1")
        finally:
            await client.channel.close()
        assert "FAILED_PRECONDITION" in str(exc.value) or "not available" in str(exc.value)
        assert worker_engine.calls == []

    @pytest.mark.asyncio
    async def test_start_workflow_rejects_mismatched_payload_tenant_before_engine(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.start_workflow(
                    workflow_type="MemorySynthesisWorkflow",
                    args=[],
                    task_queue="memory-synthesis",
                    wire={"tenant_id": "tenant-b"},
                )
        finally:
            await client.channel.close()
        assert "PERMISSION_DENIED" in str(exc.value)
        assert worker_engine.calls == []

    @pytest.mark.asyncio
    async def test_get_task_status_requires_tenant_id(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens, tenants=()))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.get_task_status("wf-1")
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
        worker_engine: _RecordingEngine,
        permissions: tuple[str, ...],
        rpc: str,
    ) -> None:
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens, permissions=permissions))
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

    @pytest.mark.asyncio
    async def test_get_task_status_rejects_cross_project_before_engine(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.get_task_status("tenant-a:proj-b:wf-1")
        finally:
            await client.channel.close()
        assert "PERMISSION_DENIED" in str(exc.value)
        assert worker_engine.calls == []

    @pytest.mark.asyncio
    async def test_register_schedules_rejects_cross_project_before_engine(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.register_schedules(project_id="proj-b", schedules=[])
        finally:
            await client.channel.close()
        assert "PERMISSION_DENIED" in str(exc.value)
        assert worker_engine.calls == []

    @pytest.mark.asyncio
    async def test_register_schedules_forwards_authorized_project_tenant_and_schedules(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
    ) -> None:
        schedules: list[ContextUnitPayload] = [
            {
                "schedule_id": "daily-memory-synthesis",
                "cron": "0 0 * * *",
                "workflow_type": "MemorySynthesisWorkflow",
                "task_queue": "memory-synthesis",
            }
        ]
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
        try:
            result = await client.register_schedules(project_id="proj-a", schedules=schedules)
        finally:
            await client.channel.close()

        assert result == {"status": "ok", "registered_count": 1}
        assert worker_engine.registered_schedules == [("proj-a", "tenant-a", schedules)]
        assert worker_engine.registration_modes == [ScheduleRegistrationMode.UPSERT]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode", ["replace", "upsert", "delete", 1])
    async def test_register_schedules_parses_closed_mode_before_engine(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
        mode: str | int,
    ) -> None:
        """The optional payload ``mode`` reaches the engine typed; unknown values are rejected."""
        request = ContextUnit(
            payload={"project_id": "proj-a", "schedules": [], "mode": mode},
            provenance=["test:register-schedules-mode"],
        ).to_protobuf(contextunit_pb2)
        metadata = create_grpc_metadata_with_token(_bound_token(hmac_tokens), backend=HmacBackend("proj-a", _SECRET))
        channel = grpc.aio.insecure_channel(worker_grpc_addr)
        try:
            stub = worker_pb2_grpc.WorkerServiceStub(channel)
            if mode in {"replace", "upsert"}:
                _ = await stub.RegisterSchedules(request, metadata=metadata)
            else:
                with pytest.raises(grpc.aio.AioRpcError) as rejected:
                    _ = await stub.RegisterSchedules(request, metadata=metadata)
                assert rejected.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        finally:
            await channel.close()

        expected = [ScheduleRegistrationMode(mode)] if mode in {"replace", "upsert"} else []
        assert worker_engine.registration_modes == expected

    @pytest.mark.asyncio
    async def test_register_schedules_busy_returns_retryable_typed_grpc_status(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: _RecordingEngine,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def busy(
            project_id: str,
            tenant_id: str,
            schedules: list[ContextUnitPayload],
            mode: ScheduleRegistrationMode = ScheduleRegistrationMode.UPSERT,
        ) -> int:
            _ = project_id, tenant_id, schedules, mode
            raise WorkerScheduleBusyError("Schedule registration is already in progress")

        monkeypatch.setattr(worker_engine, "register_schedules", busy)
        client = _client(worker_grpc_addr, _bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as caught:
                await client.register_schedules(project_id="proj-a", schedules=[])
        finally:
            await client.channel.close()

        assert "(ABORTED)" in str(caught.value)
        assert caught.value.details["upstream_error_code"] == "WORKER_SCHEDULE_BUSY"

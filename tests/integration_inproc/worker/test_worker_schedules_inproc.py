"""WorkerService schedule registration authorization, mode parsing and busy status through grpc.aio."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import TokenBuilder, contextunit_pb2, create_grpc_metadata_with_token, worker_pb2_grpc
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.signing import HmacBackend
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.exceptions import WorkerScheduleBusyError
from contextunity.worker.schedules import ScheduleRegistrationMode

from tests.integration_inproc.loopback import open_channel
from tests.integration_inproc.worker.recording_engine import (
    SECRET,
    RecordingEngine,
    bound_token,
    worker_client,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def worker_engine() -> RecordingEngine:
    return RecordingEngine()


class TestWorkerScheduleRegistration:
    @pytest.mark.asyncio
    async def test_register_schedules_forwards_authorized_project_tenant_and_schedules(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
    ) -> None:
        schedules: list[ContextUnitPayload] = [
            {
                "schedule_id": "daily-memory-synthesis",
                "cron": "0 0 * * *",
                "workflow_type": "MemorySynthesisWorkflow",
                "task_queue": "memory-synthesis",
            }
        ]
        client = worker_client(worker_grpc_addr, bound_token(hmac_tokens))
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
        worker_engine: RecordingEngine,
        mode: str | int,
    ) -> None:
        """The optional payload ``mode`` reaches the engine typed; unknown values are rejected."""
        request = ContextUnit(
            payload={"project_id": "proj-a", "schedules": [], "mode": mode},
            provenance=["test:register-schedules-mode"],
        ).to_protobuf(contextunit_pb2)
        metadata = create_grpc_metadata_with_token(bound_token(hmac_tokens), backend=HmacBackend("proj-a", SECRET))
        async with open_channel(worker_grpc_addr) as channel:
            stub = worker_pb2_grpc.WorkerServiceStub(channel)
            if mode in {"replace", "upsert"}:
                _ = await stub.RegisterSchedules(request, metadata=metadata)
            else:
                with pytest.raises(grpc.aio.AioRpcError) as rejected:
                    _ = await stub.RegisterSchedules(request, metadata=metadata)
                assert rejected.value.code() is grpc.StatusCode.INVALID_ARGUMENT

        expected = [ScheduleRegistrationMode(mode)] if mode in {"replace", "upsert"} else []
        assert worker_engine.registration_modes == expected

    @pytest.mark.asyncio
    async def test_register_schedules_busy_returns_retryable_typed_grpc_status(
        self,
        worker_grpc_addr: str,
        hmac_tokens: TokenBuilder,
        worker_engine: RecordingEngine,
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
        client = worker_client(worker_grpc_addr, bound_token(hmac_tokens))
        try:
            with pytest.raises(PlatformServiceError) as caught:
                await client.register_schedules(project_id="proj-a", schedules=[])
        finally:
            await client.channel.close()

        assert "(ABORTED)" in str(caught.value)
        assert caught.value.details["upstream_error_code"] == "WORKER_SCHEDULE_BUSY"

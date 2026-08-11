"""
Tests for WorkerService gRPC service.
"""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import grpc
import pytest
from contextunity.core.tokens import ProjectBound
from contextunity.worker.service import WorkerService


class TestWorkerServiceInit:
    """Test WorkerService initialization."""

    def test_default_temporal_host(self, monkeypatch):
        """Verify default Temporal host."""
        monkeypatch.delenv("WORKER_TEMPORAL_HOST", raising=False)
        with patch("contextunity.worker.service.get_config") as mock_config:
            mock_config.return_value.worker_engine = "temporal"
            mock_config.return_value.temporal_host = "localhost:7233"
            mock_config.return_value.brain_endpoint = "localhost:50051"
            service = WorkerService()
        assert service.temporal_host == "localhost:7233"

    def test_custom_temporal_host(self):
        """Verify custom Temporal host."""
        service = WorkerService(temporal_host="temporal.prod:7233")
        assert service.temporal_host == "temporal.prod:7233"

    def test_initializes_temporal_engine(self):
        """Verify Temporal engine initialized by default."""
        with patch("contextunity.worker.service.get_config") as mock_config:
            mock_config.return_value.worker_engine = "temporal"
            mock_config.return_value.temporal_host = "temporal.prod:7233"
            mock_config.return_value.brain_endpoint = "brain:50051"

            service = WorkerService(temporal_host="temporal.prod:7233")
            assert hasattr(service, "engine")
            assert service.temporal_host == "temporal.prod:7233"

    def test_initializes_huey_engine(self):
        """Verify Huey engine initialized when configured."""
        with patch("contextunity.worker.service.get_config") as mock_config:
            mock_config.return_value.worker_engine = "huey"
            mock_config.return_value.brain_endpoint = "brain:50051"

            service = WorkerService()
            assert hasattr(service, "engine")
            assert service.engine.__class__.__name__ == "HueyEngine"


class _FakeServicerContext:
    """Minimal ``GrpcServicerContext`` stand-in for handler unit tests."""

    def __init__(self) -> None:
        self.code: object | None = None
        self.details: str | None = None

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        _ = metadata

    async def abort(self, code: object, details: str) -> None:
        _ = code, details

    def set_code(self, code: object) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        self.details = details

    def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()


class TestWorkerServiceTenantBinding:
    @pytest.mark.asyncio
    async def test_execute_code_fails_closed_until_sandbox_is_available(self):
        """ExecuteCode must never report success without a reviewed sandbox."""
        service = WorkerService.__new__(WorkerService)
        unit = MagicMock(payload={"code": "return 1"}, security=None)
        token = MagicMock()
        context = _FakeServicerContext()

        with (
            patch("contextunity.worker.service.parse_unit", return_value=unit),
            patch("contextunity.worker.service._get_verified_token", return_value=token),
            patch("contextunity.worker.service._authorize_worker") as authorize,
        ):
            response = await service.ExecuteCode(object(), context)

        authorize.assert_called_once_with(
            context,
            token,
            permission="worker:execute",
            rpc_name="ExecuteCode",
        )
        assert context.code == grpc.StatusCode.FAILED_PRECONDITION
        assert context.details is not None
        assert "not available" in context.details
        assert response is not None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("trigger_mode", ["scheduled", "threshold"])
    async def test_start_workflow_forwards_validated_arguments(self, trigger_mode: str):
        """The Worker RPC forwards a bounded workflow payload to its configured queue."""
        service = WorkerService.__new__(WorkerService)
        service.engine = MagicMock()
        service.engine.start_workflow = AsyncMock(return_value={"status": "started"})

        workflow_payload = {
            "tenant_id": "tenant-a",
            "trigger_mode": trigger_mode,
            "older_than_days": 30,
            "batch_size": 100,
        }
        unit = MagicMock()
        unit.payload = {
            "tenant_id": "tenant-a",
            "workflow_type": "MemorySynthesisWorkflow",
            "task_queue": "memory-synthesis",
            "args": [workflow_payload],
        }
        unit.security = None
        unit.trace_id = "trace-1"
        token = MagicMock()
        token.allowed_tenants = ("tenant-a",)
        token.project_binding = ProjectBound("proj-a")
        context = MagicMock()

        with (
            patch("contextunity.worker.service.parse_unit", return_value=unit),
            patch("contextunity.worker.service._get_verified_token", return_value=token),
            patch("contextunity.worker.service._authorize_worker") as authorize,
            patch("contextunity.worker.service.make_response", return_value=MagicMock()),
        ):
            await service.StartWorkflow(object(), context)

        authorize.assert_called_once_with(
            context,
            token,
            permission="worker:execute",
            rpc_name="StartWorkflow",
            tenant_id="tenant-a",
        )
        service.engine.start_workflow.assert_awaited_once_with(
            unit=unit,
            workflow_type="MemorySynthesisWorkflow",
            tenant_id="tenant-a",
            task_queue="memory-synthesis",
            workflow_args=[workflow_payload],
            resource_prefix="tenant-a:proj-a:",
        )

    @pytest.mark.asyncio
    async def test_get_task_status_requires_tenant_id(self):
        """Verify GetTaskStatus aborts when tenant_id cannot be resolved."""
        service = WorkerService.__new__(WorkerService)
        service.engine = MagicMock()

        unit = MagicMock()
        unit.payload = {"workflow_id": "wf-1"}
        unit.security = None
        unit.trace_id = uuid4()

        token = MagicMock()
        token.allowed_tenants = ()

        context = _FakeServicerContext()

        with (
            patch("contextunity.worker.service.parse_unit", return_value=unit),
            patch("contextunity.worker.service._get_verified_token", return_value=token),
            patch("contextunity.worker.service._authorize_worker"),
        ):
            await service.GetTaskStatus(object(), context)

        assert context.code == grpc.StatusCode.PERMISSION_DENIED

    @pytest.mark.asyncio
    async def test_get_task_status_authorizes_with_tenant(self):
        service = WorkerService.__new__(WorkerService)
        service.engine = MagicMock()
        service.engine.get_task_status = AsyncMock(return_value={"status": "running"})

        unit = MagicMock()
        unit.payload = {"workflow_id": "tenant-a:proj-a:wf-1", "tenant_id": "tenant-a"}
        unit.security = None
        unit.trace_id = "trace-1"

        token = MagicMock(project_binding=ProjectBound("proj-a"))
        context = MagicMock()

        with (
            patch("contextunity.worker.service.parse_unit", return_value=unit),
            patch("contextunity.worker.service._get_verified_token", return_value=token),
            patch("contextunity.worker.service._authorize_worker") as authorize,
            patch("contextunity.worker.service.make_response", return_value=MagicMock()),
        ):
            await service.GetTaskStatus(object(), context)

        authorize.assert_called_once_with(
            context,
            token,
            permission="worker:read",
            rpc_name="GetTaskStatus",
            tenant_id="tenant-a",
        )

    @pytest.mark.asyncio
    async def test_get_task_status_rejects_cross_project_before_engine(self):
        service = WorkerService.__new__(WorkerService)
        service.engine = MagicMock()
        service.engine.get_task_status = AsyncMock()
        unit = MagicMock(
            payload={"workflow_id": "tenant-a:proj-b:wf-1", "tenant_id": "tenant-a"},
            security=None,
        )
        context = _FakeServicerContext()
        token = MagicMock(project_binding=ProjectBound("proj-a"))

        with (
            patch("contextunity.worker.service.parse_unit", return_value=unit),
            patch("contextunity.worker.service._get_verified_token", return_value=token),
            patch("contextunity.worker.service._authorize_worker"),
        ):
            await service.GetTaskStatus(object(), context)

        assert context.code == grpc.StatusCode.PERMISSION_DENIED
        service.engine.get_task_status.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_register_schedules_authorizes_with_tenant(self):
        service = WorkerService.__new__(WorkerService)
        service.engine = MagicMock()
        service.engine.register_schedules = AsyncMock(return_value=1)

        unit = MagicMock()
        unit.payload = {
            "project_id": "proj-a",
            "tenant_id": "tenant-a",
            "schedules": [],
        }
        unit.trace_id = "trace-1"

        token = MagicMock(project_binding=ProjectBound("proj-a"))
        context = MagicMock()

        with (
            patch("contextunity.worker.service.parse_unit", return_value=unit),
            patch("contextunity.worker.service._get_verified_token", return_value=token),
            patch("contextunity.worker.service._authorize_worker") as authorize,
            patch("contextunity.worker.service.make_response", return_value=MagicMock()),
        ):
            await service.RegisterSchedules(object(), context)

        authorize.assert_called_once_with(
            context,
            token,
            permission="worker:execute",
            rpc_name="RegisterSchedules",
            tenant_id="tenant-a",
        )

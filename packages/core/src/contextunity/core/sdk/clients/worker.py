"""WorkerClient - SDK client for contextunity.worker service.
Uses ContextUnit protocol for all gRPC communication.
"""

from __future__ import annotations

from contextunity.core.grpc_client_errors import wrap_client_error

from ..contextunit import ContextUnit
from ._base import BaseServiceClient


class WorkerClient(BaseServiceClient):
    """Client for interacting with contextunity.worker using ContextUnit protocol.

    Example:
        async with WorkerClient(host="localhost:50052", token=my_token) as client:
            result = await client.start_workflow(ContextUnit(
                payload={"workflow_type": "sync", "args": ["tenant-a"]}
            ))
    """

    _service_name = "worker"
    _default_port = "50052"
    _config_url_attr = "worker_url"
    _stub_class_name = "WorkerServiceStub"

    async def start_workflow(self, unit: ContextUnit) -> ContextUnit:
        """Start a durable workflow via Temporal.

        Args:
            unit: ContextUnit with workflow_type and parameters in payload.
                  Expected payload keys:
                  - workflow_type: registered workflow name
                  - args: Additional workflow-specific parameters.

        Tenant identity is carried by the ``ContextToken`` — never passed
        in payload (SPOT). Legacy ``tenant_id`` in payload is accepted for
        back-compat but MUST match the token.

        Returns:
            ContextUnit with workflow_id and run_id in payload.
        """
        # Add provenance (create new list to avoid mutating caller's data)
        unit.provenance = list(unit.provenance) + ["sdk:worker_client:start_workflow"]

        req = unit.to_protobuf(self._cu_pb2)
        metadata = self._get_metadata()
        with wrap_client_error("Worker", "StartWorkflow"):
            response_pb = await self._stub.StartWorkflow(req, metadata=metadata)

        return ContextUnit.from_protobuf(response_pb)

    async def register_schedules(self, unit: ContextUnit) -> ContextUnit:
        """Register schedules via contextunity.worker.

        Args:
            unit (ContextUnit): The unit parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        unit.provenance = list(unit.provenance) + ["sdk:worker_client:register_schedules"]

        req = unit.to_protobuf(self._cu_pb2)
        metadata = self._get_metadata()
        with wrap_client_error("Worker", "RegisterSchedules"):
            response_pb = await self._stub.RegisterSchedules(req, metadata=metadata)

        return ContextUnit.from_protobuf(response_pb)

    async def get_task_status(self, workflow_id: str) -> ContextUnit:
        """Get status of a running workflow.

        Tenant identity is carried by the ``ContextToken`` — not an argument.

        Args:
            workflow_id: Workflow identifier.

        Returns:
            ContextUnit with status, result, or error in payload.
        """
        payload = await self._call("GetTaskStatus", {"workflow_id": workflow_id})
        return ContextUnit(payload=payload, provenance=["sdk:worker_client:get_task_status"])

    async def execute_code(
        self,
        *,
        code: str,
        language: str = "python",
        timeout_seconds: int = 30,
        sandbox: bool = True,
    ) -> ContextUnit:
        """Execute source code securely via contextunity.worker.

        Args:
            code: The source code string to execute.
            language: The runtime language (e.g., "python").
            timeout_seconds: Maximum allowed execution time in seconds.
            sandbox: Whether to execute the code in an isolated sandbox environment.

        Returns:
            ContextUnit containing the execution result (stdout, stderr, exit code)
            in its payload.

        Raises:
            PlatformServiceError: If the execution request fails.
        """
        payload = await self._call(
            "ExecuteCode",
            {
                "code": code,
                "language": language,
                "timeout": timeout_seconds,
                "sandbox": sandbox,
            },
        )
        return ContextUnit(payload=payload, provenance=["sdk:worker_client:execute_code"])


__all__ = ["WorkerClient"]

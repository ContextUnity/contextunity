"""WorkerClient - SDK client for contextunity.worker service.

Uses ContextUnit protocol for all gRPC communication.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.logging import get_contextunit_logger

from ..contextunit import ContextUnit

if TYPE_CHECKING:
    from contextunity.core import ContextToken

logger = get_contextunit_logger(__name__)

# Proto imports (lazy, may not be available)
contextunit_pb2 = None
worker_pb2_grpc = None


def _ensure_protos():
    """Lazy load proto modules.

    Both module-level globals are checked — partial assignment by tests
    (e.g. patching only ``contextunit_pb2``) must not short-circuit
    loading of the gRPC stub module.
    """
    global contextunit_pb2, worker_pb2_grpc
    if contextunit_pb2 is None or worker_pb2_grpc is None:
        try:
            from contextunity.core import contextunit_pb2 as cu_pb2
            from contextunity.core import worker_pb2_grpc as worker_grpc

            contextunit_pb2 = cu_pb2
            worker_pb2_grpc = worker_grpc
        except ImportError:
            raise ImportError("Worker gRPC protos not available")


class WorkerClient:
    """Client for interacting with contextunity.worker using ContextUnit protocol.

    Example:
        client = WorkerClient(host="localhost:50052", token=my_token)
        result = await client.start_workflow(ContextUnit(
            payload={"workflow_type": "sync", "args": ["tenant-a"]}
        ))
    """

    def __init__(
        self,
        host: str | None = None,
        token: "ContextToken | None" = None,
        tenant_id: str | None = None,
    ):
        """Initialize WorkerClient.

        Args:
            host: Specific Worker gRPC endpoint (bypasses discovery)
            token: Optional ContextToken for authorization
            tenant_id: Explicit tenant to discover Worker for
        """

        from contextunity.core.config import get_core_config

        config = get_core_config()
        self.token = token
        self._stub = None
        self.channel = None
        self.host = host

        from contextunity.core.discovery import resolve_service_endpoint
        from contextunity.core.sdk.identity import get_tenant_id

        t_id = tenant_id or get_tenant_id()
        self.host = host or resolve_service_endpoint(
            "worker", configured_host=config.worker_url, default_host="localhost:50052", tenant_id=t_id
        )
        _ensure_protos()
        from contextunity.core.grpc_utils import create_channel

        self.channel = create_channel(self.host)
        self._stub = worker_pb2_grpc.WorkerServiceStub(self.channel)

    def _get_metadata(self) -> list[tuple[str, str]]:
        """Get gRPC metadata with token for requests.

        Returns:
            List of (key, value) tuples for gRPC metadata
        """
        from contextunity.core import create_grpc_metadata_with_token
        from contextunity.core.signing import get_signing_backend

        actual_token = self.token() if callable(self.token) else self.token
        if isinstance(actual_token, str):
            return [("authorization", f"Bearer {actual_token}")]

        backend = get_signing_backend()
        return create_grpc_metadata_with_token(actual_token, backend=backend)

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

        req = unit.to_protobuf(contextunit_pb2)
        metadata = self._get_metadata()  # Include token in metadata
        response_pb = await self._stub.StartWorkflow(req, metadata=metadata)
        return ContextUnit.from_protobuf(response_pb)

    async def register_schedules(self, unit: ContextUnit) -> ContextUnit:
        """Register schedules via contextunity.worker.

        Args:
            unit: ContextUnit with schedules data in payload
                  - schedules: list of schedule dicts
                  - project_id: string

        Tenant identity is carried by the ``ContextToken`` — never passed
        in payload (SPOT).
        """
        unit.provenance = list(unit.provenance) + ["sdk:worker_client:register_schedules"]

        req = unit.to_protobuf(contextunit_pb2)
        metadata = self._get_metadata()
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
        unit = ContextUnit(
            payload={"workflow_id": workflow_id},
            provenance=["sdk:worker_client:get_task_status"],
        )

        req = unit.to_protobuf(contextunit_pb2)
        metadata = self._get_metadata()  # Include token in metadata
        response_pb = await self._stub.GetTaskStatus(req, metadata=metadata)
        return ContextUnit.from_protobuf(response_pb)

    async def execute_code(
        self,
        *,
        code: str,
        language: str = "python",
        timeout_seconds: int = 30,
        sandbox: bool = True,
    ) -> ContextUnit:
        """Execute code via contextunity.worker."""
        unit = ContextUnit(
            payload={
                "code": code,
                "language": language,
                "timeout": timeout_seconds,
                "sandbox": sandbox,
            },
            provenance=["sdk:worker_client:execute_code"],
        )

        req = unit.to_protobuf(contextunit_pb2)
        metadata = self._get_metadata()
        response_pb = await self._stub.ExecuteCode(req, metadata=metadata)
        return ContextUnit.from_protobuf(response_pb)


__all__ = ["WorkerClient"]

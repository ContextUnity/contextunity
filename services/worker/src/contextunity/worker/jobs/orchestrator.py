"""Temporal workflows for tool/graph orchestration."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from contextunity.core.sdk.types import ToolPayload, ToolResult
from contextunity.core.types import ContextUnitPayload, is_object_dict
from temporalio import workflow
from temporalio.common import RetryPolicy

if TYPE_CHECKING:
    from contextunity.worker.core.registry import WorkerRegistry

_FEDERATED_TOOL_RETRY_POLICY = RetryPolicy(
    maximum_attempts=3,
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=1),
)

_ROUTER_GRAPH_RETRY_POLICY = RetryPolicy(
    maximum_attempts=1,
)

_ACTIVITY_FEDERATED_TOOL = "contextunity.worker.execute_federated_tool"
_ACTIVITY_ROUTER_GRAPH = "contextunity.worker.execute_router_graph"


def _require_tool_result(value: object, *, activity_name: str) -> ToolResult:
    if not is_object_dict(value):
        raise TypeError(f"{activity_name} must return ToolResult, got {type(value).__name__}")
    return value


def _require_payload(value: object, *, activity_name: str) -> ContextUnitPayload:
    if not is_object_dict(value):
        raise TypeError(f"{activity_name} must return ContextUnitPayload, got {type(value).__name__}")
    return value


@workflow.defn(name="ExecuteToolWorkflow")
class ExecuteToolWorkflow:
    """Run one federated tool call as a Temporal activity."""

    @workflow.run
    async def run(
        self,
        tool_name: str,
        tenant_id: str,
        args: ToolPayload | None = None,
    ) -> ToolResult:
        workflow.logger.info("Started ExecuteToolWorkflow for tool: %s (tenant: %s)", tool_name, tenant_id)
        raw = await workflow.execute_activity(
            _ACTIVITY_FEDERATED_TOOL,
            args=[tool_name, args or {}, tenant_id],
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=_FEDERATED_TOOL_RETRY_POLICY,
        )
        return _require_tool_result(raw, activity_name=_ACTIVITY_FEDERATED_TOOL)


@workflow.defn(name="ExecuteGraphWorkflow")
class ExecuteGraphWorkflow:
    """Run one Router graph as a Temporal activity."""

    @workflow.run
    async def run(
        self,
        graph_name: str,
        tenant_id: str,
        payload: ContextUnitPayload | None = None,
    ) -> ContextUnitPayload:
        workflow.logger.info("Started ExecuteGraphWorkflow for graph: %s (tenant: %s)", graph_name, tenant_id)
        raw = await workflow.execute_activity(
            _ACTIVITY_ROUTER_GRAPH,
            args=[graph_name, payload or {}, tenant_id],
            start_to_close_timeout=timedelta(minutes=60),
            retry_policy=_ROUTER_GRAPH_RETRY_POLICY,
        )
        return _require_payload(raw, activity_name=_ACTIVITY_ROUTER_GRAPH)


def register_all(registry: WorkerRegistry) -> None:
    """Register orchestrator workflows/activities."""
    from .orchestrator_activities import execute_federated_tool, execute_router_graph

    registry.register(
        name="orchestrator",
        queue="platform-queue",
        workflows=[ExecuteToolWorkflow, ExecuteGraphWorkflow],
        activities=[execute_federated_tool, execute_router_graph],
    )


__all__ = [
    "ExecuteGraphWorkflow",
    "ExecuteToolWorkflow",
    "register_all",
]

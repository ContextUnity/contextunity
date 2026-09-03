"""Worker orchestrator retry behavior through Temporal WorkflowEnvironment."""

from __future__ import annotations

import pytest
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.temporal_client import pydantic_data_converter
from contextunity.worker.jobs import orchestrator
from temporalio import activity
from temporalio.client import WorkflowFailureError
from temporalio.exceptions import ApplicationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import UnsandboxedWorkflowRunner, Worker

pytestmark = pytest.mark.integration


def _activity_timeout_seconds() -> float:
    timeout = activity.info().start_to_close_timeout
    if timeout is None:
        raise AssertionError("Temporal activity must have a start-to-close timeout")
    return timeout.total_seconds()


class TestActivityRetryPolicy:
    @pytest.mark.asyncio
    async def test_activity_retry_policies_distinguish_tool_and_graph(
        self,
    ) -> None:
        tool_attempts = 0
        graph_failure_attempts = 0

        @activity.defn(name="contextunity.worker.execute_federated_tool")
        async def retrying_federated_tool(
            tool_name: str,
            args: ContextUnitPayload,
            tenant_id: str,
        ) -> ContextUnitPayload:
            nonlocal tool_attempts
            tool_attempts += 1
            if tool_attempts < 3:
                raise ApplicationError("transient tool failure")
            return {
                "tool_name": tool_name,
                "args": args,
                "tenant_id": tenant_id,
                "attempt": tool_attempts,
                "timeout_seconds": _activity_timeout_seconds(),
            }

        @activity.defn(name="contextunity.worker.execute_router_graph")
        async def observable_router_graph(
            graph_name: str,
            payload: ContextUnitPayload,
            tenant_id: str,
        ) -> ContextUnitPayload:
            nonlocal graph_failure_attempts
            if graph_name == "graph-fail":
                graph_failure_attempts += 1
                raise ApplicationError("router graph failure")
            return {
                "graph_name": graph_name,
                "payload": payload,
                "tenant_id": tenant_id,
                "timeout_seconds": _activity_timeout_seconds(),
            }

        async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as environment:
            async with Worker(
                environment.client,
                task_queue="orchestrator",
                workflows=[orchestrator.ExecuteToolWorkflow, orchestrator.ExecuteGraphWorkflow],
                activities=[retrying_federated_tool, observable_router_graph],
                workflow_runner=UnsandboxedWorkflowRunner(),
            ):
                assert await environment.client.execute_workflow(
                    orchestrator.ExecuteToolWorkflow.run,
                    args=["worker_sum", "tenant-a", {"value": "ok"}],
                    id="tool-workflow",
                    task_queue="orchestrator",
                ) == {
                    "tool_name": "worker_sum",
                    "args": {"value": "ok"},
                    "tenant_id": "tenant-a",
                    "attempt": 3,
                    "timeout_seconds": 600.0,
                }

                assert await environment.client.execute_workflow(
                    orchestrator.ExecuteGraphWorkflow.run,
                    args=["graph-a", "tenant-a", {"value": "ok"}],
                    id="graph-workflow",
                    task_queue="orchestrator",
                ) == {
                    "graph_name": "graph-a",
                    "payload": {"value": "ok"},
                    "tenant_id": "tenant-a",
                    "timeout_seconds": 3600.0,
                }

                with pytest.raises(WorkflowFailureError):
                    await environment.client.execute_workflow(
                        orchestrator.ExecuteGraphWorkflow.run,
                        args=["graph-fail", "tenant-a", {"value": "ok"}],
                        id="graph-no-retry-workflow",
                        task_queue="orchestrator",
                    )

        assert graph_failure_attempts == 1

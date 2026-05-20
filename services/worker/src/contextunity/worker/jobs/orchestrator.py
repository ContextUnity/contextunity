"""Durable orchestration workflows for contextunity.worker.
The orchestrator runs two execution patterns:
- registered federated tools and Toolkit methods inside the Worker process;
- Router graphs through the Router gRPC client.
Projects can schedule these workflows through manifest-driven configuration or
invoke them explicitly through the Worker service.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict
from uuid import uuid4

from contextunity.core.sdk import FederatedToolCallContext, ToolRegistry
from contextunity.core.sdk.clients.router import RouterClient
from temporalio import activity, workflow

with workflow.unsafe.imports_passed_through():
    from contextunity.worker.core.registry import WorkerRegistry


@activity.defn(name="contextunity.worker.execute_federated_tool")
async def execute_federated_tool(tool_name: str, args: Dict[str, Any], tenant_id: str) -> Dict[str, Any]:
    """Execute a registered tool inside the Worker runtime for one tenant.

    Args:
        tool_name (str): The tool name parameter.
        args (Dict[str, Any]): Positional arguments.
        tenant_id (str): The tenant id parameter.

    Returns:
        Dict[str, Any]: A dictionary containing the results.
    """
    activity_logger = logging.getLogger("temporal.activity")
    activity_logger.info("Executing federated tool '%s' for tenant '%s'", tool_name, tenant_id)

    auth_ctx = FederatedToolCallContext(
        project_id=tenant_id,
        tool_name=tool_name,
        request_id=str(uuid4())[:8],
        caller_tenant=tenant_id,
        user_id=None,
    )

    try:
        result = await ToolRegistry.execute(tool_name=tool_name, args=args or {}, auth_ctx=auth_ctx)
        activity_logger.info("Successfully executed tool '%s'", tool_name)
        return result if isinstance(result, dict) else {"result": result}
    except Exception as e:
        activity_logger.error("Failed tool execution '%s': %s", tool_name, str(e))
        raise


@activity.defn(name="contextunity.worker.execute_router_graph")
async def execute_router_graph(graph_name: str, payload: Dict[str, Any], tenant_id: str) -> Dict[str, Any]:
    """Execute a compiled Router graph for one tenant.

    Args:
        graph_name (str): The graph name parameter.
        payload (Dict[str, Any]): The payload dictionary to process.
        tenant_id (str): The tenant id parameter.

    Returns:
        Dict[str, Any]: A dictionary containing the results.
    """
    activity_logger = logging.getLogger("temporal.activity")
    activity_logger.info(f"Executing router graph '{graph_name}' for tenant '{tenant_id}'")

    router = RouterClient()
    try:
        response = await router.execute_agent(graph_name=graph_name, payload=payload)
        activity_logger.info(f"Successfully executed graph '{graph_name}'")
        return response if isinstance(response, dict) else {}
    except Exception as e:
        activity_logger.error(f"Failed graph execution '{graph_name}': {str(e)}")
        raise


@workflow.defn(name="ExecuteToolWorkflow")
class ExecuteToolWorkflow:
    """Temporal workflow that durably executes one registered tool call."""

    @workflow.run
    async def run(self, tool_name: str, tenant_id: str, args: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """Execute the tool execution workflow loop.

        Args:
            tool_name (str): The tool name parameter.
            tenant_id (str): The tenant id parameter.
            args (Dict[str, Any] | None): Positional arguments.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        workflow.logger.info(f"Started ExecuteToolWorkflow for tool: {tool_name} (tenant: {tenant_id})")

        args = args or {}
        result = await workflow.execute_activity(
            execute_federated_tool,
            args=[tool_name, args, tenant_id],
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=None,
        )
        return result


@workflow.defn(name="ExecuteGraphWorkflow")
class ExecuteGraphWorkflow:
    """Temporal workflow that durably executes one Router graph run."""

    @workflow.run
    async def run(self, graph_name: str, tenant_id: str, payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """Execute the graph execution workflow loop.

        Args:
            graph_name (str): The graph name parameter.
            tenant_id (str): The tenant id parameter.
            payload (Dict[str, Any] | None): The payload dictionary to process.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        workflow.logger.info(f"Started ExecuteGraphWorkflow for graph: {graph_name} (tenant: {tenant_id})")

        payload = payload or {}
        result = await workflow.execute_activity(
            execute_router_graph,
            args=[graph_name, payload, tenant_id],
            start_to_close_timeout=timedelta(minutes=60),  # Graphs can take a long time
            retry_policy=None,
        )
        return result


def register_all(registry: WorkerRegistry) -> None:
    """Register module items into the Worker container.

    Args:
        registry (WorkerRegistry): The registry parameter.
    """
    registry.register(
        name="orchestrator",
        queue="platform-queue",
        workflows=[ExecuteToolWorkflow, ExecuteGraphWorkflow],
        activities=[execute_federated_tool, execute_router_graph],
    )

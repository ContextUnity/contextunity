"""Tool/graph Temporal activities."""

from __future__ import annotations

import logging
from uuid import uuid4

from contextunity.core.sdk import FederatedToolCallContext, ToolRegistry
from contextunity.core.sdk.payload import normalize_tool_result
from contextunity.core.sdk.types import ToolPayload, ToolResult
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.config import get_config
from contextunity.worker.core.brain_token import (
    bound_worker_tenant,
    create_router_client,
    resolve_brain_project_id,
)
from temporalio import activity


@activity.defn(name="contextunity.worker.execute_federated_tool")
async def execute_federated_tool(
    tool_name: str,
    args: ToolPayload,
    tenant_id: str,
) -> ToolResult:
    """Execute a registered tool inside the Worker runtime for one tenant."""
    activity_logger = logging.getLogger("temporal.activity")
    bound_tenant = bound_worker_tenant(tenant_id)
    activity_logger.info("Executing federated tool '%s' for tenant '%s'", tool_name, bound_tenant)

    auth_ctx = FederatedToolCallContext(
        project_id=resolve_brain_project_id(),
        tool_name=tool_name,
        request_id=str(uuid4())[:8],
        caller_tenant=bound_tenant,
        user_id=None,
    )

    try:
        result = await ToolRegistry.execute(tool_name=tool_name, args=args or {}, auth_ctx=auth_ctx)
        activity_logger.info("Successfully executed tool '%s'", tool_name)
        return normalize_tool_result(result)
    except Exception as exc:
        activity_logger.error("Failed tool execution '%s': %s", tool_name, exc)
        raise


@activity.defn(name="contextunity.worker.execute_router_graph")
async def execute_router_graph(
    graph_name: str,
    payload: ContextUnitPayload,
    tenant_id: str,
) -> ContextUnitPayload:
    """Execute a compiled Router graph for one tenant."""
    activity_logger = logging.getLogger("temporal.activity")
    bound_tenant = bound_worker_tenant(tenant_id)
    activity_logger.info("Executing router graph '%s' for tenant '%s'", graph_name, bound_tenant)

    project_id = resolve_brain_project_id()
    router = create_router_client(
        host=get_config().router_url,
        allowed_tenants=(bound_tenant,),
    )
    try:
        response = await router.execute_agent(
            graph_name=f"project:{project_id}:{graph_name}",
            payload=payload,
        )
        activity_logger.info("Successfully executed graph '%s'", graph_name)
        return dict(response)
    except Exception as exc:
        activity_logger.error("Failed graph execution '%s': %s", graph_name, exc)
        raise
    finally:
        await router.close()


__all__ = ["execute_federated_tool", "execute_router_graph"]

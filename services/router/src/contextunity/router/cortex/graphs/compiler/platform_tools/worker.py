"""Worker Platform Tools — workflow executors for compiled graph nodes.

Registers worker_start_workflow, worker_get_status, worker_execute_code,
worker_register_schedules into PlatformToolRegistry.
"""

from __future__ import annotations

from typing import Any, Literal

from contextunity.core import ContextUnit, get_contextunit_logger
from pydantic import BaseModel, Field

logger = get_contextunit_logger(__name__)


# ── Config Schemas ──────────────────────────────────────────────────


class WorkerStartWorkflowConfig(BaseModel, frozen=True):
    """Config for worker_start_workflow tool."""

    model_config = {"extra": "forbid"}

    workflow_type: str
    task_queue: str = "default"
    timeout_seconds: int = Field(default=300, ge=1, le=3600)
    args: dict[str, Any] = Field(default_factory=dict)


class WorkerGetStatusConfig(BaseModel, frozen=True):
    """Config for worker_get_status tool."""

    model_config = {"extra": "forbid"}

    workflow_id: str = ""


class WorkerExecuteCodeConfig(BaseModel, frozen=True):
    """Config for worker_execute_code tool."""

    model_config = {"extra": "forbid"}

    language: Literal["python", "javascript", "typescript"] = "python"
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    sandbox: bool = True


class WorkerRegisterSchedulesConfig(BaseModel, frozen=True):
    """Config for worker_register_schedules tool."""

    model_config = {"extra": "forbid"}

    schedule_name: str = ""
    cron_expression: str = ""
    workflow_type: str = ""


# ── Executor Functions ──────────────────────────────────────────────


def _get_worker_client(tenant_id: str = "default"):
    """Get WorkerClient for a tenant."""
    from contextunity.core.sdk import WorkerClient

    from contextunity.router.core.brain_token import get_brain_service_token

    return WorkerClient(tenant_id=tenant_id, token=get_brain_service_token())


async def _worker_start_workflow_executor(
    state: dict[str, Any], config: WorkerStartWorkflowConfig
) -> dict[str, Any]:
    """Start a Temporal workflow."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    client = _get_worker_client(tenant_id)
    result = await client.start_workflow(
        ContextUnit(
            payload={
                "workflow_type": config.workflow_type,
                "tenant_id": tenant_id,
                "task_queue": config.task_queue,
                "args": [config.args] if config.args else [],
                "timeout_seconds": config.timeout_seconds,
            },
            provenance=["router:platform_tool:worker_start_workflow"],
        )
    )
    payload = dict(result.payload)
    return {
        "workflow_id": payload.get("workflow_id", ""),
        "started": payload.get("status") == "started",
    }


async def _worker_get_status_executor(
    state: dict[str, Any], config: WorkerGetStatusConfig
) -> dict[str, Any]:
    """Get workflow execution status."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    workflow_id = config.workflow_id or state.get("workflow_id", "")

    client = _get_worker_client(tenant_id)
    result = await client.get_task_status(workflow_id=workflow_id, tenant_id=tenant_id)
    return dict(result.payload)


async def _worker_execute_code_executor(
    state: dict[str, Any], config: WorkerExecuteCodeConfig
) -> dict[str, Any]:
    """Execute code in a sandboxed environment."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    code = state.get("code", state.get("final_output", ""))

    client = _get_worker_client(tenant_id)
    result = await client.execute_code(
        code=str(code),
        language=config.language,
        timeout_seconds=config.timeout_seconds,
        sandbox=config.sandbox,
    )
    return dict(result.payload)


async def _worker_register_schedules_executor(
    state: dict[str, Any], config: WorkerRegisterSchedulesConfig
) -> dict[str, Any]:
    """Register a recurring workflow schedule."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )

    client = _get_worker_client(tenant_id)
    result = await client.register_schedules(
        ContextUnit(
            payload={
                "project_id": tenant_id,
                "tenant_id": tenant_id,
                "schedules": [
                    {
                        "schedule_id": config.schedule_name,
                        "workflow_name": config.workflow_type,
                        "workflow_class": None,
                        "task_queue": f"{tenant_id}-tasks",
                        "cron": config.cron_expression,
                    }
                ],
            },
            provenance=["router:platform_tool:worker_register_schedules"],
        )
    )
    payload = dict(result.payload)
    return {
        "registered": payload.get("status") == "ok",
        "registered_count": payload.get("registered_count", 0),
    }


# ── Registration ────────────────────────────────────────────────────


def register_worker_tools(registry) -> None:
    """Register all Worker tools into a PlatformToolRegistry."""
    registry.register(
        "worker_start_workflow",
        _worker_start_workflow_executor,
        WorkerStartWorkflowConfig,
        ["worker:execute"],
    )
    registry.register(
        "worker_get_status", _worker_get_status_executor, WorkerGetStatusConfig, ["worker:read"]
    )
    registry.register(
        "worker_execute_code",
        _worker_execute_code_executor,
        WorkerExecuteCodeConfig,
        ["worker:execute"],
    )
    registry.register(
        "worker_register_schedules",
        _worker_register_schedules_executor,
        WorkerRegisterSchedulesConfig,
        ["worker:execute"],
    )


__all__ = ["register_worker_tools", "WorkerStartWorkflowConfig"]

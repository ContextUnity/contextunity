"""Authenticated Worker orchestration: configured tenant scope is authority."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.config import reset_core_config
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.tools import FunctionTool, ToolRegistry
from contextunity.core.signing import reset_signing_backend
from contextunity.worker.config import WorkerConfig, reset_config, set_config
from contextunity.worker.jobs import orchestrator_activities

_WORKER_SECRET = "worker-platform-secret"


class _MutatingTool:
    def __init__(self) -> None:
        self.calls: list[FederatedToolCallContext] = []

    def __call__(self, *, ctx: FederatedToolCallContext | None = None, **_: object) -> dict[str, str]:
        if ctx is None:
            raise TypeError("ctx")
        self.calls.append(ctx)
        return {"tenant": ctx.caller_tenant, "project": ctx.project_id}


@pytest.fixture(autouse=True)
def reset_worker_auth_state() -> Iterator[None]:
    reset_config()
    reset_core_config()
    reset_signing_backend()
    ToolRegistry.clear()
    yield
    ToolRegistry.clear()
    reset_signing_backend()
    reset_config()
    reset_core_config()


def _install_worker_config(
    *,
    manifest_path: str = "",
    worker_tenants: str = "tenant-a",
    platform_secret: str = _WORKER_SECRET,
) -> None:
    set_config(
        WorkerConfig(
            worker_tenants=worker_tenants,
            manifest_path=manifest_path,
            local_mode=True,
            security=SharedSecurityConfig(platform_secret=platform_secret),
        )
    )


def _write_manifest(path: Path, project_id: str) -> None:
    path.write_text(
        f"""apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: {project_id}
  name: Sample Project
services:
  router: {{enabled: false}}
  brain: {{enabled: true}}
  worker: {{enabled: true}}
  shield: {{enabled: false}}
""",
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_federated_tool_denies_foreign_tenant_without_mutation() -> None:
    _install_worker_config()
    tool = _MutatingTool()
    ToolRegistry.register(FunctionTool("orch_sum", tool))

    with pytest.raises(SecurityError, match="outside configured scope"):
        await orchestrator_activities.execute_federated_tool("orch_sum", {}, "tenant-b")

    assert tool.calls == []


@pytest.mark.asyncio
async def test_federated_tool_accepts_bound_tenant_with_worker_project(
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, "sample-project")
    _install_worker_config(manifest_path=str(manifest), worker_tenants="tenant-a")
    tool = _MutatingTool()
    ToolRegistry.register(FunctionTool("orch_sum", tool))

    result = await orchestrator_activities.execute_federated_tool("orch_sum", {}, "tenant-a")

    assert result == {"tenant": "tenant-a", "project": "sample-project"}
    assert tool.calls[0].project_id == "sample-project"
    assert tool.calls[0].caller_tenant == "tenant-a"
    assert tool.calls[0].user_id is None

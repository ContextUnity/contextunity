"""Worker-to-Router authorization through real in-process gRPC transport."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import SecurityError
from contextunity.core.types import ContextUnitPayload
from contextunity.router.cortex.types import GraphNodeExecutor
from contextunity.router.service.execution_ports import (
    DispatcherExecutionPorts,
    default_dispatcher_execution_ports,
)
from contextunity.router.service.mixins.execution.types import ProjectGraphMap, ResolvedGraph
from contextunity.worker.config import WorkerConfig, reset_config, set_config
from contextunity.worker.jobs.orchestrator_activities import execute_router_graph
from langchain_core.runnables import RunnableConfig

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _WorkerGraph:
    """Only graph execution is fake; Router service and interceptor stay real."""

    def __init__(self) -> None:
        self.invocations = 0
        self._nodes: dict[str, GraphNodeExecutor] = {}

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return self._nodes

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = input, config, kwargs
        self.invocations += 1
        return {"worker": "accepted"}

    async def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncGenerator[dict[str, object], None]:
        _ = input, config, version, kwargs
        if False:
            yield {}


@pytest.fixture
def worker_router_graph() -> _WorkerGraph:
    return _WorkerGraph()


@pytest.fixture
def router_execution_ports(worker_router_graph: _WorkerGraph) -> DispatcherExecutionPorts:
    defaults = default_dispatcher_execution_ports()

    def resolve(
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph:
        assert graph_name == "project:test-project:test_graph"
        assert tenant_id == "test-project"
        assert "test-project" in project_graphs
        return ResolvedGraph("project:test-project:test_graph", worker_router_graph)

    return DispatcherExecutionPorts(
        access=defaults.access,
        resolve_graph=resolve,
        terminal_writer=defaults.terminal_writer,
    )


@pytest.fixture
def worker_router_runtime_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.core.config import get_core_config
    from contextunity.router.core.config import get_core_config as get_router_config

    monkeypatch.setattr(get_core_config(), "runtime_evidence_v1", False)
    monkeypatch.setattr(get_router_config(), "runtime_evidence_v1", False)


@pytest.fixture
async def worker_registered_router_grpc_addr(
    worker_router_runtime_disabled: None,
    registered_router_grpc_addr: str,
) -> AsyncGenerator[str]:
    _ = worker_router_runtime_disabled
    yield registered_router_grpc_addr


def _write_manifest(path: Path) -> None:
    path.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: test-project
  name: Worker Router authorization
services:
  router: {enabled: false}
  brain: {enabled: true}
  worker: {enabled: true}
  shield: {enabled: false}
""",
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_worker_router_authorizes_bound_tenant_and_rejects_foreign_without_graph_mutation(
    worker_registered_router_grpc_addr: str,
    tmp_path: Path,
    worker_router_graph: _WorkerGraph,
) -> None:
    manifest_path = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest_path)
    set_config(
        WorkerConfig(
            local_mode=True,
            manifest_path=str(manifest_path),
            router_url=worker_registered_router_grpc_addr,
            worker_tenants="test-project",
            security=SharedSecurityConfig(platform_secret="test-secret-1234"),
        )
    )
    try:
        result: ContextUnitPayload = await execute_router_graph(
            "test_graph",
            {"input": "value"},
            "test-project",
        )

        assert result["worker"] == "accepted"
        assert worker_router_graph.invocations == 1

        with pytest.raises(SecurityError, match="outside configured scope"):
            await execute_router_graph("test_graph", {"input": "value"}, "foreign-tenant")

        assert worker_router_graph.invocations == 1
    finally:
        reset_config()

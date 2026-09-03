from __future__ import annotations

from collections.abc import Iterator

import pytest
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import ContextUnityError
from contextunity.core.sdk import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, ToolkitResolutionError, tool
from contextunity.core.sdk.tools import FunctionTool, ToolRegistry
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.config import WorkerConfig, reset_config, set_config
from contextunity.worker.core.registry import WorkerRegistry
from contextunity.worker.jobs import orchestrator, orchestrator_activities

pytestmark = pytest.mark.unit


class _TenantBoundRouterClient:
    """External Router boundary that rejects an activity tenant drop."""

    def __init__(self, allowed_tenants: tuple[str, ...]) -> None:
        self.allowed_tenants = allowed_tenants

    async def execute_agent(
        self,
        graph_name: str,
        payload: ContextUnitPayload | None = None,
    ) -> ContextUnitPayload:
        if self.allowed_tenants != ("tenant-a",):
            raise AssertionError("Router execution must bind the activity tenant")
        return {"graph_name": graph_name, "payload": payload or {}}

    async def close(self) -> None:
        return None


@pytest.fixture(autouse=True)
def clean_registries() -> Iterator[None]:
    ToolRegistry.clear()
    yield
    ToolRegistry.clear()


@pytest.fixture(autouse=True)
def worker_test_config() -> Iterator[None]:
    set_config(
        WorkerConfig(
            local_mode=True,
            worker_tenants="tenant-a",
            security=SharedSecurityConfig(platform_secret="test-secret-1234"),
        )
    )
    try:
        yield
    finally:
        reset_config()


class TestExecuteFederatedToolActivity:
    @pytest.mark.asyncio
    async def test_executes_registered_federated_tool_locally(self, clean_registries: None) -> None:
        class _WorkerSum:
            def __call__(self, *args: object, ctx: object | None = None, **kwargs: object) -> object:
                if not isinstance(ctx, FederatedToolCallContext):
                    raise TypeError("ctx")
                a = kwargs.get("a", args[0] if args else None)
                b = kwargs.get("b", args[1] if len(args) > 1 else None)
                if not isinstance(a, int) or not isinstance(b, int):
                    raise TypeError("operands")
                return {"sum": a + b, "tenant": ctx.caller_tenant}

        ToolRegistry.register(FunctionTool("worker_sum", _WorkerSum()))
        result = await orchestrator_activities.execute_federated_tool("worker_sum", {"a": 2, "b": 4}, "tenant-a")
        assert result == {"sum": 6, "tenant": "tenant-a"}

    @pytest.mark.asyncio
    async def test_executes_toolkit_tool_locally(self, clean_registries: None) -> None:
        toolkit_cls: type[FederatedToolkit]
        try:

            class OrchestratorToolkitEcho(FederatedToolkit):
                @tool()
                async def toolkit_echo(self, value: str) -> dict[str, str]:
                    ctx = self.ctx
                    if ctx is None:
                        raise AssertionError("toolkit ctx missing")
                    return {"value": value, "tenant": ctx.caller_tenant}

            toolkit_cls = OrchestratorToolkitEcho
        except ToolkitResolutionError:
            toolkit_cls = FederatedToolkit.resolve("OrchestratorToolkitEcho")

        for definition in toolkit_cls.discover_tools().values():
            ToolRegistry.register(FunctionTool(definition.name, definition.fn))

        result = await orchestrator_activities.execute_federated_tool("toolkit_echo", {"value": "ok"}, "tenant-a")
        assert result == {"value": "ok", "tenant": "tenant-a"}

    @pytest.mark.asyncio
    async def test_missing_tool_fails_closed(self, clean_registries: None) -> None:
        with pytest.raises(ContextUnityError, match="Unknown federated tool.*'missing_tool'"):
            await orchestrator_activities.execute_federated_tool("missing_tool", {}, "tenant-a")


class TestRegisterAll:
    def test_registers_tool_and_graph_workflows(self) -> None:
        registry = WorkerRegistry()
        orchestrator.register_all(registry)

        module = registry.get_module("orchestrator")
        assert module is not None
        workflow_names = {wf.__name__ for wf in module.workflows}
        activity_names = {activity.__name__ for activity in module.activities}

        assert workflow_names == {"ExecuteToolWorkflow", "ExecuteGraphWorkflow"}
        assert activity_names == {"execute_federated_tool", "execute_router_graph"}


@pytest.mark.asyncio
async def test_execute_router_graph_forwards_activity_tenant_as_router_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Retain the narrow forwarding check; it is not authenticated tenant proof."""

    def _create_router_client(*, host: str, allowed_tenants: tuple[str, ...]) -> _TenantBoundRouterClient:
        _ = host
        return _TenantBoundRouterClient(allowed_tenants)

    monkeypatch.setattr(orchestrator_activities, "create_router_client", _create_router_client)

    result = await orchestrator_activities.execute_router_graph(
        "graph-a",
        {"input": "value"},
        "tenant-a",
    )

    assert result == {"graph_name": "project:contextworker:graph-a", "payload": {"input": "value"}}

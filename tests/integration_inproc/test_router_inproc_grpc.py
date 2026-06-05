"""In-process Router ExecuteNode: real SDK → interceptor → mixin (patched graph)."""

from __future__ import annotations

import contextunity.router.service.mixins.execution.node as node_module
import pytest
from contextunity.core import ContextToken
from contextunity.router.service.mixins.execution.types import ResolvedGraph

pytestmark = pytest.mark.inproc


class _MockNodeExecutor:
    async def ainvoke(self, state, config=None):
        return {"result": f"mocked_{state.get('val')}"}


class _MockGraph:
    def __init__(self):
        self.nodes = {"allowed_node": _MockNodeExecutor(), "hidden_node": _MockNodeExecutor()}


async def _noop_log(*args, **kwargs):
    return None


@pytest.mark.asyncio
async def test_execute_node_roundtrip(
    router_grpc_addr: str, router_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        node_module,
        "resolve_graph",
        lambda graph_id, tenant, project_graphs: ResolvedGraph("project:tenant-1:test_graph", _MockGraph()),
    )
    monkeypatch.setattr(
        node_module,
        "prepare_execution",
        lambda params, tenant, token, configs: (params.input, {}, "user-123", [], None, None),
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda token: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(node_module, "log_execution_trace", _noop_log)
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, permission=None, rpc_name=None: "fake-token",
    )

    from contextunity.core import RouterClient

    client = RouterClient(host=router_grpc_addr, token=router_token)
    try:
        payload = await client.execute_node(
            "test_graph",
            "allowed_node",
            state={"val": "inproc"},
        )
        assert payload.get("node_name") == "allowed_node"
        assert payload.get("output") == {"result": "mocked_inproc"}
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_execute_node_permission_denied(
    router_grpc_addr: str, deny_token_no_service_perms: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        node_module,
        "resolve_graph",
        lambda graph_id, tenant, project_graphs: ResolvedGraph("project:tenant-1:test_graph", _MockGraph()),
    )
    monkeypatch.setattr(
        node_module,
        "prepare_execution",
        lambda params, tenant, token, configs: (params.input, {}, "user-123", [], None, None),
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda token: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(node_module, "log_execution_trace", _noop_log)
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, permission=None, rpc_name=None: "fake-token",
    )

    from contextunity.core import RouterClient

    client = RouterClient(host=router_grpc_addr, token=deny_token_no_service_perms)
    from contextunity.core.exceptions import PlatformServiceError

    try:
        with pytest.raises(PlatformServiceError) as exc:
            await client.execute_node("test_graph", "allowed_node", state={"val": "x"})
        assert "PERMISSION_DENIED" in str(exc.value)
    finally:
        await client.close()

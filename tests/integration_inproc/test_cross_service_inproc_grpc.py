"""Cross-service in-process: same HMAC token hits Worker and Router boundaries."""

from __future__ import annotations

import contextunity.router.service.mixins.execution.node as node_module
import pytest
from contextunity.core import ContextToken, ContextUnit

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
async def test_same_token_worker_and_router_roundtrips(
    worker_grpc_addr: str,
    router_grpc_addr: str,
    token_builder,
    monkeypatch: pytest.MonkeyPatch,
):
    token: ContextToken = token_builder.mint_root(
        user_ctx={},
        permissions=("worker:execute", "worker:read", "router:execute_node"),
        ttl_s=3600.0,
    )

    from contextunity.core import RouterClient, WorkerClient

    monkeypatch.setattr(
        node_module,
        "resolve_graph",
        lambda graph_id, tenant, project_graphs: ("project:tenant-1:test_graph", _MockGraph()),
    )
    monkeypatch.setattr(
        node_module,
        "prepare_execution",
        lambda params, tenant, token, configs: (params.input, {}, "user-123", [], None, None),
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda _t: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(node_module, "log_execution_trace", _noop_log)
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, permission=None, rpc_name=None: "fake-token",
    )

    w = WorkerClient(host=worker_grpc_addr, token=token)
    r = RouterClient(host=router_grpc_addr, token=token)
    try:
        wf = await w.start_workflow(
            ContextUnit(
                payload={
                    "workflow_type": "sync",
                    "tenant_id": "tenant-b",
                    "args": [],
                },
            )
        )
        assert wf.payload.get("workflow_id") == "wf-inproc"

        node_out = await r.execute_node("test_graph", "allowed_node", state={"val": "cross"})
        assert node_out.get("output") == {"result": "mocked_cross"}
    finally:
        await w.channel.close()
        await r.close()

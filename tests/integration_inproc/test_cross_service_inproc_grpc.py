"""Cross-service in-process: same HMAC token hits Worker and Router boundaries."""

from __future__ import annotations

import contextunity.router.service.mixins.execution.node as node_module
import contextunity.router.service.mixins.execution.runtime_evidence_finalizer as finalizer_module
import contextunity.router.service.mixins.execution.runtime_evidence_setup as runtime_evidence_module
import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.mixins.execution.types import ResolvedGraph
from contextunity.router.service.payloads import ExecuteAgentPayload

pytestmark = pytest.mark.inproc


class _MockNodeExecutor:
    async def ainvoke(self, state, config=None):
        return {"result": f"mocked_{state.get('val')}"}


class _MockGraph:
    def __init__(self):
        self.nodes = {"allowed_node": _MockNodeExecutor(), "hidden_node": _MockNodeExecutor()}


async def _noop_log(*args: object, **kwargs: object) -> TraceFinalizationReceipt:
    _ = args
    snapshot = kwargs.get("terminal_snapshot")
    assert isinstance(snapshot, TerminalTraceSnapshot)
    return {
        "trace_id": str(snapshot.identity.trace_id),
        "graph_run_id": str(snapshot.identity.run_id),
        "digest": "b" * 64,
        "outcome": "created",
    }


def _prepared_execution(
    params: ExecuteAgentPayload,
    tenant: object,
    token: object,
    configs: object,
):
    _ = tenant, token, configs
    tracer = BrainAutoTracer()
    return (
        params.input,
        {
            "project_config": {
                "project_id": "tenant-1",
                "registration_hash": "a" * 64,
            }
        },
        "user-123",
        [tracer],
        tracer,
    )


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
        allowed_tenants=("test-project",),
        ttl_s=3600.0,
    )

    from contextunity.core import RouterClient, WorkerClient

    monkeypatch.setattr(
        node_module,
        "resolve_graph",
        lambda graph_id, tenant, project_graphs: ResolvedGraph("project:tenant-1:test_graph", _MockGraph()),
    )
    monkeypatch.setattr(
        node_module,
        "prepare_execution",
        _prepared_execution,
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda _t: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(finalizer_module, "finalize_terminal_trace", _noop_log)
    monkeypatch.setattr(runtime_evidence_module, "get_core_config", lambda: RouterConfig())
    verified_router_token = ContextToken(
        token_id="inproc-cross-router-token",
        user_id="user-123",
        project_binding=ProjectBound("tenant-1"),
        allowed_tenants=("tenant-1",),
    )
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, permission=None, rpc_name=None: verified_router_token,
    )

    w = WorkerClient(host=worker_grpc_addr, token=token)
    r = RouterClient(host=router_grpc_addr, token=token)
    try:
        wf = await w.start_workflow(
            workflow_type="sync",
            args=[],
        )
        assert wf.get("workflow_id") == "wf-inproc"

        node_out = await r.execute_node("test_graph", "allowed_node", state={"val": "cross"})
        assert node_out.get("output") == {"result": "mocked_cross"}
    finally:
        await w.channel.close()
        await r.close()

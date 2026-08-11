"""In-process Router ExecuteNode: real SDK → interceptor → mixin (patched graph)."""

from __future__ import annotations

from uuid import UUID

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
        _prepared_execution,
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda token: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(finalizer_module, "finalize_terminal_trace", _noop_log)
    monkeypatch.setattr(runtime_evidence_module, "get_core_config", lambda: RouterConfig())
    verified_token = ContextToken(
        token_id="inproc-router-token",
        user_id="user-123",
        project_binding=ProjectBound("tenant-1"),
        allowed_tenants=("tenant-1",),
    )
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, permission=None, rpc_name=None: verified_token,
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
async def test_fault_spool_disposition_requires_admin_write(
    router_grpc_addr: str,
    deny_token_no_service_perms: ContextToken,
) -> None:
    from contextunity.core import RouterClient
    from contextunity.core.exceptions import PlatformServiceError

    client = RouterClient(host=router_grpc_addr, token=deny_token_no_service_perms)
    try:
        with pytest.raises(PlatformServiceError) as exc:
            await client.discard_fault_spool_record(
                record_id=UUID("00000000-0000-0000-0000-000000000001"),
                disposition_id="operator:discard:1",
                reason_code="operator.not_replayable",
            )
        assert "PERMISSION_DENIED" in str(exc.value)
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
        _prepared_execution,
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda token: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(finalizer_module, "finalize_terminal_trace", _noop_log)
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

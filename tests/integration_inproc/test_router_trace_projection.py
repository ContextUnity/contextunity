"""In-process ExecuteNode coverage for Router execution projections."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    RouterClient,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.types import GraphNodeExecutor
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import (
    DispatcherExecutionPorts,
    default_dispatcher_execution_ports,
)
from contextunity.router.service.interceptors import RouterPermissionInterceptor
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    ProjectGraphMap,
    ResolvedGraph,
)
from contextunity.router.service.payloads import ExecuteAgentPayload
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableConfig

pytestmark = pytest.mark.inproc

_PROJECT_ID = "test-project"
_TENANT_ID = "tenant-1"
_GRAPH_KEY = "projection-graph"
_GRAPH_NAME = f"project:{_PROJECT_ID}:{_GRAPH_KEY}"
_NODE_NAME = "projection-node"
_MODEL_RUN_ID = UUID("10000000-0000-4000-8000-000000000021")


@dataclass(slots=True)
class _TerminalCapture:
    snapshots: list[TerminalTraceSnapshot] = field(default_factory=list)

    async def write(
        self,
        *,
        tenant_id: str,
        params: ExecuteAgentPayload,
        metadata: ExecutionMetadata,
        effective_user_id: str | None,
        graph_name: str,
        terminal_snapshot: TerminalTraceSnapshot,
    ) -> TraceFinalizationReceipt:
        _ = tenant_id, params, metadata, effective_user_id, graph_name
        self.snapshots.append(terminal_snapshot)
        return {
            "trace_id": str(terminal_snapshot.identity.trace_id),
            "graph_run_id": str(terminal_snapshot.identity.run_id),
            "digest": "d" * 64,
            "outcome": "created",
        }


class _ProjectionNode:
    """Node that emits usage through the callback surface supplied by ExecuteNode."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
    ) -> object:
        _ = input
        callbacks = config.get("callbacks") if config is not None else None
        if not isinstance(callbacks, list):
            raise AssertionError("ExecuteNode did not provide callback composition")
        tracer = next(
            (callback for callback in callbacks if isinstance(callback, BrainAutoTracer)),
            None,
        )
        if tracer is None:
            raise AssertionError("ExecuteNode did not provide BrainAutoTracer")
        await tracer.on_chat_model_start(
            {"name": "projection-model"},
            [],
            run_id=_MODEL_RUN_ID,
        )
        await tracer.on_chat_model_end(
            ChatResult(
                generations=[ChatGeneration(message=AIMessage(content=""))],
                llm_output={
                    "token_usage": {
                        "prompt_tokens": 17,
                        "completion_tokens": 5,
                        "total_tokens": 22,
                        "total_cost": 0.25,
                    }
                },
            ),
            run_id=_MODEL_RUN_ID,
        )
        return {"answer": "projection-ok"}


class _ProjectionGraph:
    def __init__(self, node: _ProjectionNode) -> None:
        self._nodes: dict[str, GraphNodeExecutor] = {_NODE_NAME: node}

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
        return {"answer": "graph-ok"}

    async def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncGenerator[dict[str, object]]:
        _ = input, config, version, kwargs
        if False:
            yield {}


def _registration_bundle() -> JsonDict:
    return {
        "project_id": _PROJECT_ID,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": _GRAPH_KEY,
        "graph": {
            _GRAPH_KEY: {
                "builtin": "dispatcher",
                "router_callbacks": [_NODE_NAME],
            }
        },
        "policy": {},
    }


def _execution_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("router:execute_node",),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="projection-user",
        ttl_s=3600.0,
    )


async def _register(
    address: str,
    token_builder: TokenBuilder,
) -> ContextUnitPayload:
    channel = grpc.aio.insecure_channel(address)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        bundle = _registration_bundle()
        unit = ContextUnit(payload={"bundle": bundle})
        token = token_builder.mint_root(
            user_ctx={},
            permissions=("router:introspect", f"tools:register:{_PROJECT_ID}"),
            project_binding=ProjectBound(_PROJECT_ID),
            allowed_tenants=(_TENANT_ID,),
            user_id="projection-user",
            ttl_s=3600.0,
        )
        response = await stub.RegisterManifest(
            unit.to_protobuf(contextunit_pb2),
            metadata=create_grpc_metadata_with_token(token, backend=get_signing_backend()),
        )
        return ContextUnit.from_protobuf(response).payload
    finally:
        await channel.close()


@asynccontextmanager
async def _router_server(
    config: RouterConfig,
    node: _ProjectionNode,
    capture: _TerminalCapture,
) -> AsyncGenerator[str]:
    defaults = default_dispatcher_execution_ports()

    def resolve(
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph:
        assert graph_name == _GRAPH_NAME
        assert tenant_id == _TENANT_ID
        assert _PROJECT_ID in project_graphs
        return ResolvedGraph(_GRAPH_NAME, _ProjectionGraph(node))

    ports = DispatcherExecutionPorts(
        access=defaults.access,
        resolve_graph=resolve,
        terminal_writer=capture.write,
    )
    dispatcher = DispatcherService(execution_ports=ports)
    server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=config)])
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


@pytest.mark.asyncio
async def test_execute_node_projects_real_tracer_usage_and_security_flags(
    token_builder: TokenBuilder,
    router_permission_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Public ExecuteNode composes the real tracer and closes trusted flags."""
    monkeypatch.setattr(router_permission_config, "runtime_evidence_v1", True)
    node = _ProjectionNode()
    capture = _TerminalCapture()
    async with _router_server(router_permission_config, node, capture) as address:
        registered = await _register(address, token_builder)
        assert registered.get("status") == "ok"
        client = RouterClient(host=address, token=_execution_token(token_builder))
        try:
            response = await client.execute_node(
                _GRAPH_NAME,
                _NODE_NAME,
                state={"messages": [{"role": "user", "content": "projection"}]},
            )
        finally:
            await client.close()

    assert response["output"] == {"answer": "projection-ok"}
    assert len(capture.snapshots) == 1
    snapshot = capture.snapshots[0]
    assert snapshot.security_flags == ("auth:verified", "shield:not-evaluated")
    assert snapshot.usage.input_tokens == 17
    assert snapshot.usage.output_tokens == 5
    assert snapshot.usage.cost_micros == 250_000
    assert snapshot.steps
    assert snapshot.steps[0].usage.input_tokens == 17
    assert snapshot.steps[0].usage.output_tokens == 5
    assert snapshot.steps[0].usage.cost_micros == 250_000
    assert snapshot.control_evidence.input_tokens == 17
    assert snapshot.control_evidence.output_tokens == 5
    assert snapshot.control_evidence.cost_micros == 250_000

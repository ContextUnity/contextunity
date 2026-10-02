"""Typed public-composition fixtures for Router runtime-evidence callers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Never, override
from uuid import UUID

import grpc
from contextunity.core import (
    ContextToken,
    ProjectBound,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
)
from contextunity.core import (
    ContextUnit as ContextUnitModel,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from grpc.aio import Metadata
from grpc.aio import ServicerContext as GrpcServicerContext
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.types import GraphNodeExecutor, RunnableGraph
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import DispatcherExecutionPorts
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    ProjectGraphMap,
    ResolvedGraph,
)
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteNodePayload

from .runtime_evidence_server_support import create_runtime_evidence_server

type CallerPath = Literal["execute_agent", "stream_agent", "execute_node"]
type FailureMode = Literal["cancel", "error"]
type MetadataValue = str | bytes
type GrpcMetadata = Metadata | Sequence[tuple[str, MetadataValue]]

PROJECT_ID = "project-1"
TENANT_ID = "tenant-1"
GRAPH_KEY = "graph-1"
GRAPH_ID = f"project:{PROJECT_ID}:{GRAPH_KEY}"
NODE_NAME = "node_1"
SECRET_CANARY = "router-runtime-secret-canary"
TRACE_ID = UUID("30000000-0000-4000-8000-000000000003")
CALLER_PATHS: tuple[CallerPath, ...] = ("execute_agent", "stream_agent", "execute_node")


class ServicerContext(
    GrpcServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit]
):
    """Typed in-process context; success and cancellation never abort it."""

    def __init__(self, metadata: Metadata | None = None) -> None:
        self.metadata = Metadata() if metadata is None else metadata

    @override
    async def read(self) -> contextunit_pb2.ContextUnit:
        raise RuntimeError("request streaming is not used")

    @override
    async def write(self, message: contextunit_pb2.ContextUnit) -> None:
        _ = message

    @override
    async def send_initial_metadata(self, initial_metadata: GrpcMetadata) -> None:
        _ = initial_metadata

    @override
    async def abort(
        self,
        code: grpc.StatusCode,
        details: str = "",
        trailing_metadata: GrpcMetadata = (),
    ) -> Never:
        raise RuntimeError(f"unexpected abort: {code.name}: {details}: {trailing_metadata}")

    @override
    def set_trailing_metadata(self, trailing_metadata: GrpcMetadata) -> None:
        _ = trailing_metadata

    @override
    def invocation_metadata(self) -> Metadata | None:
        return self.metadata

    @override
    def set_code(self, code: grpc.StatusCode) -> None:
        _ = code

    @override
    def set_details(self, details: str) -> None:
        _ = details

    @override
    def set_compression(self, compression: grpc.Compression) -> None:
        _ = compression

    @override
    def disable_next_message_compression(self) -> None:
        return None

    @override
    def peer(self) -> str:
        return "in-process"

    @override
    def peer_identities(self) -> Iterable[bytes] | None:
        return None

    @override
    def peer_identity_key(self) -> str | None:
        return None

    @override
    def auth_context(self) -> Mapping[str, Iterable[bytes]]:
        return {}


class NodeExecutor:
    def __init__(self, *, failure: FailureMode | None) -> None:
        self._failure = failure

    async def ainvoke(self, input: object, *, config: RunnableConfig | None = None) -> object:
        _ = input, config
        if self._failure == "cancel":
            raise asyncio.CancelledError(SECRET_CANARY)
        if self._failure == "error":
            raise RuntimeError(SECRET_CANARY)
        return {"answer": "node-ok"}


class Graph:
    def __init__(self, *, failure: FailureMode | None) -> None:
        self._failure = failure
        self.invocation_count = 0
        self._nodes: dict[str, GraphNodeExecutor] = {NODE_NAME: NodeExecutor(failure=failure)}

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return self._nodes

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = input, config, kwargs
        self.invocation_count += 1
        if self._failure == "cancel":
            raise asyncio.CancelledError(SECRET_CANARY)
        if self._failure == "error":
            raise RuntimeError(SECRET_CANARY)
        return {"answer": "agent-ok"}

    async def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncIterator[dict[str, object]]:
        _ = input, config, version, kwargs
        if self._failure == "cancel":
            raise asyncio.CancelledError("raw stream cancellation detail")
        if self._failure == "error":
            raise RuntimeError("raw stream failure detail")
        run_id = "40000000-0000-4000-8000-000000000004"
        yield {
            "event": "on_chain_start",
            "name": "LangGraph",
            "run_id": run_id,
            "parent_ids": [],
            "data": {"input": {}},
        }
        yield {
            "event": "on_chain_start",
            "name": NODE_NAME,
            "run_id": run_id,
            "parent_ids": [],
            "data": {"input": {"request": "stream_agent"}},
        }
        yield {
            "event": "on_custom_event",
            "name": "brain_event",
            "run_id": run_id,
            "parent_ids": [],
            "data": {
                "event": {
                    "provider": "brain",
                    "evidence_ref": "brain:retrieval:17",
                }
            },
        }
        yield {
            "event": "on_chain_end",
            "name": NODE_NAME,
            "run_id": run_id,
            "parent_ids": [],
            "data": {"output": {"_steps": [{"provider": "brain"}]}},
        }
        yield {
            "event": "on_chain_end",
            "name": "LangGraph",
            "run_id": run_id,
            "parent_ids": [],
            "data": {"output": {"answer": "stream-ok"}},
        }


@dataclass(frozen=True, slots=True)
class PersistenceRecord:
    snapshot: TerminalTraceSnapshot


@dataclass(slots=True)
class BrainCapture:
    records: list[PersistenceRecord] = field(default_factory=list)
    access_calls: int = 0
    resolution_calls: int = 0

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
        self.records.append(PersistenceRecord(terminal_snapshot))
        return {
            "trace_id": str(terminal_snapshot.identity.trace_id),
            "graph_run_id": str(terminal_snapshot.identity.run_id),
            "digest": "c" * 64,
            "outcome": "created",
        }


def execution_ports(
    *,
    graph: RunnableGraph,
    capture: BrainCapture,
    denied: bool = False,
    permissions: tuple[str, ...] = (),
) -> DispatcherExecutionPorts:
    """Create explicit public Router execution collaborators for one scenario."""
    token = ContextToken(
        token_id="token-1",
        user_id="user-1",
        permissions=permissions,
        project_binding=ProjectBound(PROJECT_ID),
        allowed_tenants=(TENANT_ID,),
    )

    def access(
        unit: ContextUnitModel,
        context: object,
        *,
        permission: str = Permissions.ROUTER_EXECUTE,
        rpc_name: str = "ExecuteDispatcher",
    ) -> ContextToken:
        _ = unit, context, permission, rpc_name
        capture.access_calls += 1
        if denied:
            raise SecurityError("execution denied")
        return token

    def resolve(graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap) -> ResolvedGraph:
        capture.resolution_calls += 1
        assert graph_name == GRAPH_ID
        assert tenant_id == TENANT_ID
        assert PROJECT_ID in project_graphs
        return ResolvedGraph(GRAPH_ID, graph)

    return DispatcherExecutionPorts(
        access=access, resolve_graph=resolve, terminal_writer=capture.write
    )


def request(path: CallerPath) -> contextunit_pb2.ContextUnit:
    payload = (
        ExecuteNodePayload(
            graph_name=GRAPH_ID, node_name=NODE_NAME, state={"request": "node"}
        ).model_dump()
        if path == "execute_node"
        else ExecuteAgentPayload(agent_id=GRAPH_ID, input={"request": path}).model_dump()
    )
    return ContextUnitModel(payload=payload, trace_id=TRACE_ID).to_protobuf(contextunit_pb2)


async def server(
    ports: DispatcherExecutionPorts,
    *,
    verdict_enabled: bool = False,
    observability: dict[str, object] | None = None,
) -> DispatcherService:
    token = ContextToken(
        token_id="registration-token",
        user_id="user-1",
        permissions=(f"tools:register:{PROJECT_ID}",),
        project_binding=ProjectBound(PROJECT_ID),
        allowed_tenants=(TENANT_ID,),
    )
    metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend())
    return await create_runtime_evidence_server(
        ServicerContext(Metadata(*metadata)),
        execution_ports=ports,
        verdict_enabled=verdict_enabled,
        observability=observability,
    )


async def run_success(dispatcher: DispatcherService, path: CallerPath) -> None:
    if path == "execute_agent":
        assert (await dispatcher.ExecuteAgent(request(path), ServicerContext())).payload[
            "answer"
        ] == "agent-ok"
    elif path == "execute_node":
        assert (await dispatcher.ExecuteNode(request(path), ServicerContext())).payload[
            "output"
        ] == {"answer": "node-ok"}
    else:
        responses = [
            item async for item in dispatcher.StreamAgent(request(path), ServicerContext())
        ]
        assert responses[-1].payload["answer"] == "stream-ok"


async def run_terminal_failure(dispatcher: DispatcherService, path: CallerPath) -> None:
    if path == "stream_agent":
        async for _ in dispatcher.StreamAgent(request(path), ServicerContext()):
            pass
    elif path == "execute_agent":
        _ = await dispatcher.ExecuteAgent(request(path), ServicerContext())
    else:
        _ = await dispatcher.ExecuteNode(request(path), ServicerContext())

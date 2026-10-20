"""Supported Router server construction for runtime-evidence caller tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Never, override

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.sdk.payload import get_str
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from grpc.aio import Metadata, ServicerContext
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.types import GraphNodeExecutor
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import DispatcherExecutionPorts
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload

PROJECT_ID = "project-1"
TENANT_ID = "tenant-1"
GRAPH_KEY = "graph-1"
NODE_NAME = "node_1"
type MetadataValue = str | bytes
type GrpcMetadata = Metadata | Sequence[tuple[str, MetadataValue]]


class RuntimeEvidenceContext(
    ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit]
):
    """Typed in-process gRPC context that records terminal status."""

    def __init__(self, metadata: Metadata | None = None) -> None:
        self._metadata = Metadata() if metadata is None else metadata
        self.code_value: grpc.StatusCode | None = None
        self.details_value: str | None = None

    @override
    async def read(self) -> contextunit_pb2.ContextUnit:
        raise RuntimeError("request streaming is not used")

    @override
    async def write(self, message: contextunit_pb2.ContextUnit) -> None:
        _ = message

    @override
    async def send_initial_metadata(self, initial_metadata: GrpcMetadata) -> None:
        _ = initial_metadata

    async def abort(
        self,
        code: grpc.StatusCode,
        details: str = "",
        trailing_metadata: GrpcMetadata = (),
    ) -> Never:
        _ = code, details, trailing_metadata
        raise RuntimeError("unexpected abort")

    @override
    def set_trailing_metadata(self, trailing_metadata: GrpcMetadata) -> None:
        _ = trailing_metadata

    @override
    def invocation_metadata(self) -> Metadata:
        return self._metadata

    @override
    def set_code(self, code: grpc.StatusCode) -> None:
        self.code_value = code

    @override
    def set_details(self, details: str) -> None:
        self.details_value = details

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


def signed_registration_context(
    monkeypatch: pytest.MonkeyPatch,
    *,
    project_id: str = PROJECT_ID,
    tenant_id: str = PROJECT_ID,
) -> RuntimeEvidenceContext:
    """Build the supported typed context with an exact signed registration token."""
    from contextunity.core.config import get_core_config
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import ContextToken, ProjectBound

    secret = "runtime-evidence-registration-secret"
    config = get_core_config()
    monkeypatch.setattr(config.security, "platform_secret", secret)
    monkeypatch.setattr(config.security, "project_secret", "")
    token = ContextToken(
        token_id="runtime-evidence-registration",
        permissions=(f"tools:register:{project_id}",),
        project_binding=ProjectBound(project_id),
        allowed_tenants=(tenant_id,),
    )
    raw_token = serialize_token(token, backend=HmacBackend(project_id, secret))
    return RuntimeEvidenceContext(Metadata(("authorization", f"Bearer {raw_token}")))


class RuntimeEvidenceNodeExecutor:
    """Public graph-node fixture used by ExecuteNode composition tests."""

    def __init__(self) -> None:
        self.invocation_count = 0

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = input, config, kwargs
        self.invocation_count += 1
        return {"answer": "node-ok"}


class RuntimeEvidenceGraph:
    """Typed graph fixture exposing only explicitly registered nodes."""

    def __init__(self, node_names: Sequence[str]) -> None:
        self._nodes: dict[str, GraphNodeExecutor] = {
            node_name: RuntimeEvidenceNodeExecutor() for node_name in node_names
        }
        self._probes = tuple(
            node for node in self._nodes.values() if isinstance(node, RuntimeEvidenceNodeExecutor)
        )

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return self._nodes

    @property
    def invocation_count(self) -> int:
        """Return total direct-node calls observed by this public graph probe."""
        return sum(node.invocation_count for node in self._probes)

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = input, config, kwargs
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
        if False:
            yield {}


@dataclass(slots=True)
class RuntimeEvidenceTerminalCapture:
    """Typed public TerminalTraceWriter capture for accepted execution tests."""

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
            "digest": "c" * 64,
            "outcome": "created",
        }


def runtime_evidence_registration_bundle(
    *,
    project_id: str = PROJECT_ID,
    tenant_id: str = TENANT_ID,
    graph_key: str = GRAPH_KEY,
    callbacks: Sequence[str] = (NODE_NAME,),
    verdict_enabled: bool = False,
    observability: dict[str, object] | None = None,
) -> dict[str, object]:
    config: dict[str, object] = {}
    graph_entry: dict[str, object] = {"config": config, "router_callbacks": list(callbacks)}
    if verdict_enabled:
        config["verdict"] = {"verifier_ref": "node:verifier"}
        graph_entry["nodes"] = [
            {"name": "verifier", "type": "llm", "model": get_default_model()},
            {"name": NODE_NAME, "type": "llm", "model": get_default_model()},
        ]
        graph_entry["edges"] = [
            {"from_node": "__start__", "to_node": "verifier"},
            {"from_node": "verifier", "to_node": NODE_NAME},
            {"from_node": NODE_NAME, "to_node": "__end__"},
        ]
    else:
        graph_entry["builtin"] = "dispatcher"
    bundle: dict[str, object] = {
        "project_id": project_id,
        "allowed_tenants": [tenant_id],
        "default_graph": graph_key,
        "graph": {graph_key: graph_entry},
        "policy": {},
    }
    if observability is not None:
        bundle["observability"] = observability
    return bundle


async def create_runtime_evidence_server(
    context: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    *,
    execution_ports: DispatcherExecutionPorts,
    verdict_enabled: bool = False,
    registration_bundle: dict[str, object] | None = None,
    observability: dict[str, object] | None = None,
) -> DispatcherService:
    """Register the test project through the public DispatcherService RPC."""
    server = DispatcherService(execution_ports=execution_ports)
    bundle = registration_bundle or runtime_evidence_registration_bundle(
        verdict_enabled=verdict_enabled,
        observability=observability,
    )
    request = ContextUnit(payload={"bundle": bundle})
    response = await server.RegisterManifest(request.to_protobuf(contextunit_pb2), context)
    assert get_str(ContextUnit.from_protobuf(response).payload, "status") == "ok"
    return server

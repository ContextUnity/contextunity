"""Django request authentication through the embedded SDK and Router transport."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, TokenBuilder
from contextunity.core.config import SharedConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.client import close_contextunity_runtimes
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import serialize_token
from contextunity.core.tokens import ProjectBound
from contextunity.router.cortex.types.graph import GraphNodeExecutor
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.execution_ports import DispatcherExecutionPorts
from contextunity.router.service.mixins.execution.types import ExecutionMetadata, ProjectGraphMap, ResolvedGraph
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.security import validate_dispatcher_access
from django.conf import settings
from django.http import HttpRequest
from langchain_core.runnables import RunnableConfig


@dataclass
class _RouterObservations:
    """Record calls that passed the real Router permission interceptor."""

    handler_entries: list[str] = field(default_factory=list)
    caller_ids: list[str | None] = field(default_factory=list)
    peer_addresses: list[str] = field(default_factory=list)


class _NoOpGraph:
    """Keep Router execution deterministic after its real auth boundary."""

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return {}

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = input, config, kwargs
        return {"result": "served"}

    def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncIterator[dict[str, object]]:
        _ = input, config, version, kwargs

        async def _events() -> AsyncIterator[dict[str, object]]:
            yield {"event": "on_chain_end"}

        return _events()


@pytest.fixture
def router_observations() -> _RouterObservations:
    """Expose only the Router handler evidence needed by this auth seam."""
    return _RouterObservations()


@pytest.fixture
def close_sdk_runtime() -> Iterator[None]:
    """Close process-local SDK runtimes after this isolated integration test."""
    yield
    assert close_contextunity_runtimes(timeout=5.0)


@pytest.fixture
def router_execution_ports(router_observations: _RouterObservations) -> DispatcherExecutionPorts:
    """Use production authorization and a deterministic graph after authorization."""

    def access(
        unit: ContextUnit,
        context: object,
        *,
        permission: str = Permissions.ROUTER_EXECUTE,
        rpc_name: str = "ExecuteAgent",
    ) -> ContextToken:
        router_observations.handler_entries.append(rpc_name)
        peer = getattr(context, "peer", None)
        if callable(peer):
            router_observations.peer_addresses.append(str(peer()))
        token = validate_dispatcher_access(
            unit,
            context,
            permission=permission,
            rpc_name=rpc_name,
        )
        router_observations.caller_ids.append(token.user_id)
        return token

    def resolve_graph(
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph:
        graph_key = graph_name.rsplit(":", 1)[-1]
        registry_name = project_graphs[tenant_id][graph_key]
        return ResolvedGraph(name=registry_name, graph=_NoOpGraph())

    async def write_terminal_trace(
        *,
        tenant_id: str,
        params: ExecuteAgentPayload,
        metadata: ExecutionMetadata,
        effective_user_id: str | None,
        graph_name: str,
        terminal_snapshot: TerminalTraceSnapshot,
    ) -> TraceFinalizationReceipt:
        _ = tenant_id, params, metadata, effective_user_id, graph_name
        return {
            "trace_id": str(terminal_snapshot.identity.trace_id),
            "graph_run_id": str(terminal_snapshot.identity.run_id),
            "digest": "0" * 64,
            "outcome": "created",
        }

    return DispatcherExecutionPorts(
        access=access,
        resolve_graph=resolve_graph,
        terminal_writer=write_terminal_trace,
    )


def _request_with_signed_token(
    token_builder: TokenBuilder,
    *,
    user_id: str,
    project_id: str,
    backend: HmacBackend,
) -> tuple[HttpRequest, str]:
    """Put one serialized signed ContextToken in a Django Authorization header."""
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(Permissions.ROUTER_EXECUTE,),
        project_binding=ProjectBound(project_id),
        allowed_tenants=(project_id,),
        user_id=user_id,
        ttl_s=3600.0,
    )
    bearer = serialize_token(token, backend=backend)
    request = HttpRequest()
    request.META["HTTP_AUTHORIZATION"] = f"Bearer {bearer}"
    return request, bearer


def _tamper_signature(bearer: str) -> str:
    """Change a signature byte while preserving the serialized token shape."""
    unsigned, signature = bearer.rsplit(".", 1)
    index = len(signature) // 2
    replacement = "A" if signature[index] != "A" else "B"
    return f"{unsigned}.{signature[:index]}{replacement}{signature[index + 1 :]}"


@pytest.fixture(autouse=True)
def router_tool_executor_events(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> Iterator[tuple[threading.Event, threading.Event] | None]:
    """Track server-side start and completion for the Django lifecycle seam."""
    if cast(pytest.Item, request.node).name != "test_django_bootstrap_and_lifecycle_share_project_runtime_transport":
        yield None
        return

    from contextunity.core import contextunit_pb2
    from contextunity.router.service.mixins.stream import StreamMixin
    from grpc.aio import ServicerContext

    started = threading.Event()
    completed = threading.Event()
    original_executor_stream = StreamMixin.ToolExecutorStream

    async def tracked_executor_stream(
        self: StreamMixin,
        request_iterator: AsyncIterator[contextunit_pb2.ContextUnit],
        context: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        started.set()
        try:
            async for response in original_executor_stream(self, request_iterator, context):
                yield response
        finally:
            completed.set()

    monkeypatch.setattr(StreamMixin, "ToolExecutorStream", tracked_executor_stream)
    yield started, completed


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_django_client_binds_overlapping_signed_requests_and_rejects_invalid_auth(
    registered_router_grpc_addr: str,
    router_observations: _RouterObservations,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    close_sdk_runtime: None,
) -> None:
    """The public Django accessor keeps concurrent request identity call-scoped."""
    from contextunity.core.config import get_core_config
    from contextunity.django import contextunity_client

    _ = close_sdk_runtime
    if not settings.configured:
        settings.configure(DEFAULT_CHARSET="utf-8", SECRET_KEY="django-inproc-test")

    manifest_path = tmp_path / "contextunity.project.yaml"
    _ = manifest_path.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: test-project
  name: Django in-process test
  allowed_tenants: [test-project]
services:
  router:
    enabled: true
router:
  default_graph: test_graph
  graph:
    test_graph:
      builtin: dispatcher
      router_callbacks: [allowed_node]
  config:
    models:
      llm:
        default: openai/gpt-5.6-luna
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_MANIFEST_PATH", str(manifest_path))
    monkeypatch.setenv("CU_ROUTER_GRPC_URL", registered_router_grpc_addr)
    monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setattr(get_core_config(), "router_url", registered_router_grpc_addr)

    from contextunity.core import grpc_utils

    original_create_channel = grpc_utils.create_channel
    created_channels: list[grpc.aio.Channel] = []

    def tracked_channel(
        target: str,
        config: SharedConfig | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> grpc.aio.Channel:
        channel = original_create_channel(
            target,
            config,
            tls_server_name_override=tls_server_name_override,
        )
        created_channels.append(channel)
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", tracked_channel)

    same_project_backend = HmacBackend("test-project", "test-secret-1234")
    request_a, _ = _request_with_signed_token(
        token_builder,
        user_id="caller-a",
        project_id="test-project",
        backend=same_project_backend,
    )
    request_b, _ = _request_with_signed_token(
        token_builder,
        user_id="caller-b",
        project_id="test-project",
        backend=same_project_backend,
    )
    client_a = contextunity_client(request=request_a)
    client_b = contextunity_client(request=request_b)

    result_a, result_b = await asyncio.gather(
        client_a.execute_agent(graph_name="test-project:test_graph", payload={"input": "request-a"}),
        client_b.execute_agent(graph_name="test-project:test_graph", payload={"input": "request-b"}),
    )

    assert result_a.get("result") == "served"
    assert result_b.get("result") == "served"
    assert sorted(caller_id for caller_id in router_observations.caller_ids if caller_id is not None) == [
        "caller-a",
        "caller-b",
    ]
    assert router_observations.handler_entries == ["ExecuteAgent", "ExecuteAgent"]
    assert len(router_observations.peer_addresses) == 2
    assert len(set(router_observations.peer_addresses)) == 1
    assert len(created_channels) == 1

    served_calls = len(router_observations.handler_entries)
    tampered_request, signed_bearer = _request_with_signed_token(
        token_builder,
        user_id="tampered-caller",
        project_id="test-project",
        backend=same_project_backend,
    )
    tampered_request.META["HTTP_AUTHORIZATION"] = f"Bearer {_tamper_signature(signed_bearer)}"
    with pytest.raises(Exception):
        tampered_client = contextunity_client(request=tampered_request)
        _ = await tampered_client.execute_agent(
            graph_name="test-project:test_graph",
            payload={"input": "tampered"},
        )
    assert len(router_observations.handler_entries) == served_calls


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_django_bootstrap_and_lifecycle_share_project_runtime_transport(
    registered_router_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    close_sdk_runtime: None,
    router_tool_executor_events: tuple[threading.Event, threading.Event] | None,
) -> None:
    """Legacy bootstrap and Django worker hooks share one registered SDK runtime."""
    from asgiref.typing import ASGI3Application, ASGIReceiveCallable, ASGISendCallable, Scope
    from contextunity.core import grpc_utils, router_pb2_grpc
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk.bootstrap import bootstrap_django
    from contextunity.core.sdk.streaming import bidi as bidi_module
    from contextunity.core.sdk.tools import ToolRegistry, federated_tool
    from contextunity.django import asgi as asgi_module
    from contextunity.django import wsgi as wsgi_module

    _ = close_sdk_runtime
    assert router_tool_executor_events is not None
    server_stream_started, server_stream_completed = router_tool_executor_events
    if not settings.configured:
        settings.configure(DEFAULT_CHARSET="utf-8", SECRET_KEY="django-inproc-test")

    monkeypatch.setattr(ToolRegistry, "_tools", {})

    @federated_tool("lifecycle_probe")
    def lifecycle_probe() -> dict[str, str]:
        return {"status": "ok"}

    _ = lifecycle_probe

    manifest_path = tmp_path / "contextunity.project.yaml"
    _ = manifest_path.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: test-project
  name: Django lifecycle in-process test
  allowed_tenants: [test-project]
services:
  router:
    enabled: true
router:
  default_graph: test_graph
  graph:
    test_graph:
      nodes:
        - name: allowed_node
          type: tool
          tool_binding: federated:lifecycle_probe
      edges:
        - from_node: allowed_node
          to_node: allowed_node
      router_callbacks: [allowed_node]
  config:
    models:
      llm:
        default: openai/gpt-5.6-luna
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_MANIFEST_PATH", str(manifest_path))
    monkeypatch.setenv("CU_ROUTER_GRPC_URL", registered_router_grpc_addr)
    monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setattr(get_core_config(), "router_url", registered_router_grpc_addr)

    registration_calls: list[str] = []
    executor_stream_calls: list[object] = []
    executor_stream_started = threading.Event()
    original_stub_init = cast(
        Callable[[router_pb2_grpc.RouterServiceStub, grpc.Channel], None],
        router_pb2_grpc.RouterServiceStub.__init__,
    )

    def tracked_stub_init(stub: router_pb2_grpc.RouterServiceStub, channel: grpc.Channel) -> None:
        original_stub_init(stub, channel)
        original_registration = getattr(stub, "RegisterManifest")
        original_executor_stream = getattr(stub, "ToolExecutorStream")

        def tracked_registration(*args: object, **kwargs: object) -> object:
            registration_calls.append("RegisterManifest")
            return original_registration(*args, **kwargs)

        def tracked_executor_stream(*args: object, **kwargs: object) -> object:
            stream = original_executor_stream(*args, **kwargs)
            executor_stream_calls.append(stream)
            executor_stream_started.set()
            return stream

        setattr(stub, "RegisterManifest", tracked_registration)
        setattr(stub, "ToolExecutorStream", tracked_executor_stream)

    monkeypatch.setattr(router_pb2_grpc.RouterServiceStub, "__init__", tracked_stub_init)

    stream_controls: list[bidi_module.StreamLoopControl] = []
    original_stream_loop_control = bidi_module.StreamLoopControl

    class TrackedStreamLoopControl(original_stream_loop_control):
        def __init__(self) -> None:
            super().__init__()
            stream_controls.append(self)

    monkeypatch.setattr(bidi_module, "StreamLoopControl", TrackedStreamLoopControl)

    created_async_channels: list[grpc.aio.Channel] = []
    original_create_channel = grpc_utils.create_channel

    def tracked_async_channel(
        target: str,
        config: SharedConfig | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> grpc.aio.Channel:
        channel = original_create_channel(
            target,
            config,
            tls_server_name_override=tls_server_name_override,
        )
        created_async_channels.append(channel)
        return channel

    monkeypatch.setattr(grpc_utils, "create_channel", tracked_async_channel)

    created_sync_channels: list[grpc.Channel] = []
    original_create_channel_sync = grpc_utils.create_channel_sync

    def tracked_sync_channel(
        target: str,
        config: SharedConfig | None = None,
    ) -> grpc.Channel:
        channel = original_create_channel_sync(target, config)
        created_sync_channels.append(channel)
        return channel

    monkeypatch.setattr(grpc_utils, "create_channel_sync", tracked_sync_channel)

    bootstrap_threads: list[threading.Thread] = []
    original_thread_start = threading.Thread.start

    def tracked_thread_start(thread: threading.Thread) -> None:
        if thread.name.startswith("cu-bootstrap-"):
            bootstrap_threads.append(thread)
        original_thread_start(thread)

    monkeypatch.setattr(threading.Thread, "start", tracked_thread_start)

    bootstrap_django(manifest_path=str(manifest_path), start_executor=True)

    try:
        assert await asyncio.to_thread(executor_stream_started.wait, 5.0)
        assert await asyncio.to_thread(server_stream_started.wait, 5.0)

        wsgi_module.post_worker_init(object())

        messages: list[dict[str, object]] = [
            {"type": "lifespan.startup"},
            {"type": "lifespan.shutdown"},
        ]
        sent: list[dict[str, object]] = []

        async def host_application(
            scope: Scope,
            receive: ASGIReceiveCallable,
            send: ASGISendCallable,
        ) -> None:
            _ = scope, receive, send
            raise AssertionError("lifespan messages must stay in the Django adapter")

        async def receive() -> dict[str, object]:
            return messages.pop(0)

        async def send(message: dict[str, object]) -> None:
            sent.append(message)

        lifespan_scope = cast(
            Scope,
            cast(object, {"type": "lifespan", "asgi": {"version": "3.0", "spec_version": "2.0"}}),
        )
        application: ASGI3Application = asgi_module.ContextUnityASGILifespan(host_application)
        await application(
            lifespan_scope,
            cast(ASGIReceiveCallable, receive),
            cast(ASGISendCallable, send),
        )
        wsgi_module.worker_exit(object(), object())

        assert sent == [
            {"type": "lifespan.startup.complete"},
            {"type": "lifespan.shutdown.complete"},
        ]
        assert registration_calls == ["RegisterManifest"]
        assert len(executor_stream_calls) == 1
        assert created_sync_channels == []
        assert await asyncio.to_thread(server_stream_completed.wait, 5.0)
        assert len(created_async_channels) == 1
        assert bootstrap_threads == []
    finally:
        if stream_controls:
            for control in stream_controls:
                control.cancel()
        if bootstrap_threads:
            for thread in bootstrap_threads:
                await asyncio.to_thread(thread.join, 5.0)

"""Django synchronous streaming through the embedded SDK runtime."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, TokenBuilder
from contextunity.core.config import SharedConfig, get_core_config
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.client import close_contextunity_runtimes
from contextunity.core.sdk.clients.router import RouterClient
from contextunity.core.sdk.models import UnitMetrics
from contextunity.core.sdk.responses import StreamPayload, TraceFinalizationReceipt
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import serialize_token
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.router.cortex.types.graph import GraphNodeExecutor
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.execution_ports import DispatcherExecutionPorts
from contextunity.router.service.mixins.execution.types import ExecutionMetadata, ProjectGraphMap, ResolvedGraph
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.security import validate_dispatcher_access
from django.conf import settings
from django.http import HttpRequest
from langchain_core.runnables import RunnableConfig

_RouterStreamItem = tuple[str, StreamPayload, UnitMetrics | None]


@runtime_checkable
class _ClosableRouterStream(Protocol):
    """Expose the async-generator cleanup implemented by RouterClient."""

    def __aiter__(self) -> AsyncIterator[_RouterStreamItem]: ...

    async def __anext__(self) -> _RouterStreamItem: ...

    async def aclose(self) -> None: ...


@dataclass
class _RouterObservations:
    """Record identities admitted by the real Router permission interceptor."""

    caller_ids: list[str | None] = field(default_factory=list)


@dataclass
class _GraphStreamState:
    """Observe the real Router stream source while the sync consumer pauses."""

    started: threading.Event = field(default_factory=threading.Event)
    stopped: threading.Event = field(default_factory=threading.Event)
    produced: int = 0
    failure_after: int | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def record_produced(self) -> None:
        with self.lock:
            self.produced += 1

    def produced_count(self) -> int:
        with self.lock:
            return self.produced


class _StreamingGraph:
    """Emit an endless, fast Router event stream for bounded-read proof."""

    def __init__(self, state: _GraphStreamState) -> None:
        self._state = state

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
            self._state.started.set()
            index = 0
            try:
                while True:
                    self._state.record_produced()
                    yield {
                        "event": "on_custom_event",
                        "name": "brain_event",
                        "data": {"event": {"index": index}},
                    }
                    index += 1
                    if self._state.failure_after == index:
                        raise RuntimeError("queue-bound graph failure")
                    await asyncio.sleep(0)
            finally:
                self._state.stopped.set()

        return _events()


@pytest.fixture
def router_observations() -> _RouterObservations:
    """Expose the Router identities checked by its production access validator."""
    return _RouterObservations()


@pytest.fixture
def graph_stream_state() -> _GraphStreamState:
    """Share stream production and cleanup observations with the test graph."""
    return _GraphStreamState()


@pytest.fixture
def router_execution_ports(
    router_observations: _RouterObservations,
    graph_stream_state: _GraphStreamState,
) -> DispatcherExecutionPorts:
    """Run task-owned graph events behind the production Router access validator."""

    def access(
        unit: ContextUnit,
        context: object,
        *,
        permission: str = Permissions.ROUTER_EXECUTE,
        rpc_name: str = "ExecuteAgent",
    ) -> ContextToken:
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
        return ResolvedGraph(name=registry_name, graph=_StreamingGraph(graph_stream_state))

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


@pytest.fixture
def close_sdk_runtime() -> Iterator[None]:
    """Close the request-scoped project runtime after this isolated test."""
    yield
    assert close_contextunity_runtimes(timeout=5.0)


def _request_with_signed_token(
    token_builder: TokenBuilder,
    *,
    user_id: str,
    project_id: str,
    backend: HmacBackend,
) -> HttpRequest:
    """Put one serialized project-bound token in a Django request header."""
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(Permissions.ROUTER_EXECUTE,),
        project_binding=ProjectBound(project_id),
        allowed_tenants=(project_id,),
        user_id=user_id,
        ttl_s=3600.0,
    )
    request = HttpRequest()
    request.META["HTTP_AUTHORIZATION"] = f"Bearer {serialize_token(token, backend=backend)}"
    return request


def _install_router_stream_read_spy(monkeypatch: pytest.MonkeyPatch) -> Callable[[], int]:
    """Count RouterClient reads while forwarding and closing its real iterator."""
    reads_lock = threading.Lock()
    router_reads: list[int] = []
    original_stream_agent = RouterClient.stream_agent

    async def tracked_stream_agent(
        client: RouterClient,
        graph_name: str,
        payload: ContextUnitPayload | None = None,
        metadata: JsonDict | None = None,
    ) -> AsyncIterator[_RouterStreamItem]:
        source = original_stream_agent(client, graph_name, payload, metadata)
        assert isinstance(source, _ClosableRouterStream)
        try:
            async for event in source:
                with reads_lock:
                    router_reads.append(len(router_reads) + 1)
                yield event
        finally:
            await source.aclose()

    monkeypatch.setattr(RouterClient, "stream_agent", tracked_stream_agent)

    def router_read_count() -> int:
        with reads_lock:
            return len(router_reads)

    return router_read_count


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_sync_router_stream_reuses_request_runtime(
    registered_router_grpc_addr: str,
    router_observations: _RouterObservations,
    graph_stream_state: _GraphStreamState,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    close_sdk_runtime: None,
) -> None:
    """Bound Router reads, cancel on sync close, and reuse the request channel."""
    from contextunity.core import grpc_utils
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream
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
  name: Django sync streaming test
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

    monkeypatch.setattr(grpc_utils, "create_channel", tracked_channel)

    request = _request_with_signed_token(
        token_builder,
        user_id="sync-caller",
        project_id="test-project",
        backend=HmacBackend("test-project", "test-secret-1234"),
    )
    project_client = contextunity_client(request=request)

    unary_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "warm shared runtime"},
    )
    assert unary_result.get("result") == "served"
    assert len(created_channels) == 1

    router_read_count = _install_router_stream_read_spy(monkeypatch)

    stream = sync_router_stream(
        client=project_client,
        graph_name="test-project:test_graph",
        payload={"input": "sync stream"},
        heartbeat_timeout=1.0,
    )
    first_event = await asyncio.to_thread(next, stream)
    assert first_event is not None
    assert first_event[0] == "brain_event"
    assert await asyncio.to_thread(graph_stream_state.started.wait, 2.0)

    loop = asyncio.get_running_loop()
    saturation_deadline = loop.time() + 1.5
    while router_read_count() < 7 and loop.time() < saturation_deadline:
        await asyncio.sleep(0.01)
    reads_at_pause = router_read_count()
    produced_at_pause = graph_stream_state.produced_count()
    await asyncio.sleep(0.2)
    reads_after_pause = router_read_count()

    await asyncio.to_thread(stream.close)
    graph_stopped = await asyncio.to_thread(graph_stream_state.stopped.wait, 2.0)
    reads_after_close = router_read_count()

    followup_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "reuse runtime after stream close"},
    )
    channel_count_after_followup = len(created_channels)
    channel_state_before_runtime_close = created_channels[0].get_state(try_to_connect=False)
    runtime_closed = close_contextunity_runtimes(timeout=2.0)
    channel_state_after_runtime_close = created_channels[0].get_state(try_to_connect=False)

    failures: list[str] = []
    if reads_at_pause > 7:
        failures.append(
            f"RouterClient read {reads_at_pause} events while the consumer paused; the composite pipeline cap is 7"
        )
    if reads_after_pause != reads_at_pause:
        failures.append(
            f"RouterClient reads advanced from {reads_at_pause} to {reads_after_pause} during the paused interval"
        )
    if produced_at_pause <= 7:
        failures.append(f"Router produced only {produced_at_pause} events while paused; the bound was not exercised")
    if not graph_stopped:
        failures.append("Router graph did not stop within 2 seconds after the sync iterator closed")
    if reads_after_close != reads_after_pause:
        failures.append(f"RouterClient read count advanced after close from {reads_after_pause} to {reads_after_close}")
    if followup_result.get("result") != "served":
        failures.append("follow-up unary call failed after closing the sync stream")
    if channel_count_after_followup != 1:
        failures.append(
            f"request runtime created {channel_count_after_followup} channels before final close; expected one"
        )
    if channel_state_before_runtime_close == grpc.ChannelConnectivity.SHUTDOWN:
        failures.append("request runtime channel shut down before its final close")
    if not runtime_closed:
        failures.append("request runtime did not close cleanly")
    if channel_state_after_runtime_close != grpc.ChannelConnectivity.SHUTDOWN:
        failures.append("request runtime channel remained open after final close")
    if router_observations.caller_ids != ["sync-caller", "sync-caller", "sync-caller"]:
        failures.append(f"Router observed unexpected request identities: {router_observations.caller_ids}")
    assert not failures, "; ".join(failures)


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_django_runtime_stream_bounds_reads_and_cancels_on_close(
    registered_router_grpc_addr: str,
    router_observations: _RouterObservations,
    graph_stream_state: _GraphStreamState,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    close_sdk_runtime: None,
) -> None:
    """Bound real Router reads while the Django caller waits for its next event."""
    from contextunity.core import grpc_utils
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
  name: Django runtime stream test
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

    monkeypatch.setattr(grpc_utils, "create_channel", tracked_channel)

    request = _request_with_signed_token(
        token_builder,
        user_id="runtime-caller",
        project_id="test-project",
        backend=HmacBackend("test-project", "test-secret-1234"),
    )
    project_client = contextunity_client(request=request)

    unary_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "warm shared runtime"},
    )
    assert unary_result.get("result") == "served"
    assert len(created_channels) == 1

    router_read_count = _install_router_stream_read_spy(monkeypatch)
    stream = project_client.stream_agent(
        "test-project:test_graph",
        {"input": "paused request stream"},
    )
    assert isinstance(stream, _ClosableRouterStream)
    first_event = await anext(stream)
    assert first_event[0] == "brain_event"
    assert await asyncio.to_thread(graph_stream_state.started.wait, 2.0)

    await asyncio.sleep(0.25)
    reads_at_pause = router_read_count()
    produced_at_pause = graph_stream_state.produced_count()
    graph_active_before_close = not graph_stream_state.stopped.is_set()
    await asyncio.sleep(0.2)
    reads_after_pause = router_read_count()

    await stream.aclose()
    graph_stopped = await asyncio.to_thread(graph_stream_state.stopped.wait, 2.0)
    reads_after_close = router_read_count()

    followup_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "reuse runtime after stream close"},
    )
    channel_count_after_followup = len(created_channels)
    channel_state_before_runtime_close = created_channels[0].get_state(try_to_connect=False)
    runtime_closed = close_contextunity_runtimes(timeout=2.0)
    channel_state_after_runtime_close = created_channels[0].get_state(try_to_connect=False)

    failures: list[str] = []
    if reads_at_pause > 4:
        failures.append(
            f"RouterClient read {reads_at_pause} events while the facade consumer paused; the runtime pipeline cap is 4"
        )
    if reads_after_pause != reads_at_pause:
        failures.append(
            f"RouterClient reads advanced from {reads_at_pause} to {reads_after_pause} during the paused interval"
        )
    if produced_at_pause <= 4:
        failures.append(
            f"Router produced only {produced_at_pause} events while paused; the runtime bound was not exercised"
        )
    if not graph_active_before_close:
        failures.append("Router graph finished before the facade stream closed")
    if not graph_stopped:
        failures.append("Router graph did not stop within 2 seconds after the facade iterator closed")
    if reads_after_close != reads_after_pause:
        failures.append(f"RouterClient read count advanced after close from {reads_after_pause} to {reads_after_close}")
    if followup_result.get("result") != "served":
        failures.append("follow-up unary call failed after closing the facade stream")
    if channel_count_after_followup != 1:
        failures.append(
            f"request runtime created {channel_count_after_followup} channels before final close; expected one"
        )
    if channel_state_before_runtime_close == grpc.ChannelConnectivity.SHUTDOWN:
        failures.append("request runtime channel shut down before its final close")
    if not runtime_closed:
        failures.append("request runtime did not close cleanly")
    if channel_state_after_runtime_close != grpc.ChannelConnectivity.SHUTDOWN:
        failures.append("request runtime channel remained open after final close")
    if router_observations.caller_ids != ["runtime-caller", "runtime-caller", "runtime-caller"]:
        failures.append(f"Router observed unexpected request identities: {router_observations.caller_ids}")
    assert not failures, "; ".join(failures)


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_django_runtime_stream_delivers_error_after_bounded_queue_drains(
    registered_router_grpc_addr: str,
    router_observations: _RouterObservations,
    graph_stream_state: _GraphStreamState,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    close_sdk_runtime: None,
) -> None:
    """Drain a full runtime queue and surface its real Router stream failure."""
    from contextunity.core import grpc_utils
    from contextunity.django import contextunity_client

    _ = close_sdk_runtime
    graph_stream_state.failure_after = 3
    if not settings.configured:
        settings.configure(DEFAULT_CHARSET="utf-8", SECRET_KEY="django-inproc-test")

    manifest_path = tmp_path / "contextunity.project.yaml"
    _ = manifest_path.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: test-project
  name: Django runtime stream error test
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

    monkeypatch.setattr(grpc_utils, "create_channel", tracked_channel)

    request = _request_with_signed_token(
        token_builder,
        user_id="runtime-error-caller",
        project_id="test-project",
        backend=HmacBackend("test-project", "test-secret-1234"),
    )
    project_client = contextunity_client(request=request)
    unary_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "warm shared runtime"},
    )
    assert unary_result.get("result") == "served"
    assert len(created_channels) == 1

    router_read_count = _install_router_stream_read_spy(monkeypatch)
    stream = project_client.stream_agent(
        "test-project:test_graph",
        {"input": "bounded queue then failure"},
    )
    first_event = await anext(stream)
    assert first_event[0] == "brain_event"
    assert await asyncio.to_thread(graph_stream_state.started.wait, 2.0)

    deadline = asyncio.get_running_loop().time() + 2.0
    while router_read_count() < 3 and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.01)
    reads_at_pause = router_read_count()
    await asyncio.sleep(0.1)
    reads_after_pause = router_read_count()

    events = [first_event]
    with pytest.raises(Exception, match="queue-bound graph failure"):
        while True:
            events.append(await anext(stream))

    graph_stopped = await asyncio.to_thread(graph_stream_state.stopped.wait, 2.0)
    reads_after_error = router_read_count()
    followup_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "reuse runtime after stream failure"},
    )

    assert reads_at_pause == 3
    assert reads_after_pause == reads_at_pause
    assert len(events) == 3
    assert all(event[0] == "brain_event" for event in events)
    assert graph_stopped
    assert reads_after_error == reads_after_pause
    assert followup_result.get("result") == "served"
    assert len(created_channels) == 1
    assert router_observations.caller_ids == [
        "runtime-error-caller",
        "runtime-error-caller",
        "runtime-error-caller",
    ]


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
async def test_django_runtime_close_terminates_active_full_stream(
    registered_router_grpc_addr: str,
    router_observations: _RouterObservations,
    graph_stream_state: _GraphStreamState,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    close_sdk_runtime: None,
) -> None:
    """Terminate an active public Django stream when its shared runtime closes."""
    from contextunity.core import grpc_utils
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
  name: Django active runtime shutdown test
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

    monkeypatch.setattr(grpc_utils, "create_channel", tracked_channel)

    request = _request_with_signed_token(
        token_builder,
        user_id="runtime-close-caller",
        project_id="test-project",
        backend=HmacBackend("test-project", "test-secret-1234"),
    )
    project_client = contextunity_client(request=request)
    unary_result = await project_client.execute_agent(
        graph_name="test-project:test_graph",
        payload={"input": "warm shared runtime"},
    )
    assert unary_result.get("result") == "served"
    assert len(created_channels) == 1

    router_read_count = _install_router_stream_read_spy(monkeypatch)
    stream = project_client.stream_agent(
        "test-project:test_graph",
        {"input": "active runtime shutdown"},
    )
    assert isinstance(stream, _ClosableRouterStream)
    try:
        first_event = await anext(stream)
        assert first_event[0] == "brain_event"
        assert await asyncio.to_thread(graph_stream_state.started.wait, 2.0)

        loop = asyncio.get_running_loop()
        saturation_deadline = loop.time() + 2.0
        while router_read_count() < 4 and loop.time() < saturation_deadline:
            await asyncio.sleep(0.01)
        reads_at_pause = router_read_count()
        produced_at_pause = graph_stream_state.produced_count()
        await asyncio.sleep(0.2)
        reads_after_pause = router_read_count()

        assert reads_at_pause == 4, "the two-event runtime relay queue did not reach its full backpressure point"
        assert produced_at_pause > 4, "the runtime relay backpressure point was not exercised"
        assert reads_after_pause == reads_at_pause

        runtime_closed = await asyncio.wait_for(
            asyncio.to_thread(close_contextunity_runtimes, timeout=1.0),
            timeout=2.5,
        )
        assert runtime_closed, "shared runtime thread did not stop within its close bound"
        assert await asyncio.wait_for(asyncio.to_thread(graph_stream_state.stopped.wait, 2.0), timeout=2.2)

        buffered_events = [first_event]
        buffered_events.append(await asyncio.wait_for(anext(stream), timeout=1.0))
        buffered_events.append(await asyncio.wait_for(anext(stream), timeout=1.0))
        with pytest.raises((asyncio.CancelledError, grpc.RpcError)):
            await asyncio.wait_for(anext(stream), timeout=1.0)

        assert all(event[0] == "brain_event" for event in buffered_events)
        assert router_read_count() == reads_at_pause, "Router reads advanced beyond the full queue after runtime close"
        assert router_observations.caller_ids == ["runtime-close-caller", "runtime-close-caller"]
        assert created_channels[0].get_state(try_to_connect=False) == grpc.ChannelConnectivity.SHUTDOWN
    finally:
        await stream.aclose()

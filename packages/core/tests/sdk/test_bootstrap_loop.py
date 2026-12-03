"""Public Router-registration retry behavior."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path

import grpc
import pytest
import yaml
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.config import reset_core_config
from contextunity.core.manifest import ArtifactGenerator, ContextUnityProject
from contextunity.core.sdk.bootstrap import api as bootstrap_api
from contextunity.core.sdk.bootstrap.loop import bootstrap_runtime_loop
from contextunity.core.sdk.clients.router import RouterClient
from contextunity.core.sdk.config import ProjectBootstrapConfig
from contextunity.core.sdk.identity import reset_project_identity, set_project_identity, set_worker_bindings
from contextunity.core.sdk.streaming.bidi import StreamLoopControl
from contextunity.core.signing import HmacBackend

pytestmark = pytest.mark.unit


class RouterRpcError(grpc.RpcError):
    def __init__(self, status: grpc.StatusCode, message: str) -> None:
        self.status = status
        self.message = message

    def code(self) -> grpc.StatusCode:
        return self.status

    def details(self) -> str:
        return self.message


class RouterChannel:
    def __init__(self, target: str = "") -> None:
        self.target = target
        self.closed = False

    def close(self) -> None:
        self.closed = True


class RouterRegistrationStub:
    def __init__(
        self,
        channel: object,
        outcomes: deque[grpc.RpcError | contextunit_pb2.ContextUnit],
        request_payloads: list[dict[str, object]],
    ) -> None:
        self.channel = channel
        self.outcomes = outcomes
        self.request_payloads = request_payloads

    def RegisterManifest(
        self,
        request: object,
        *,
        metadata: object,
        wait_for_ready: bool,
        timeout: object,
    ) -> contextunit_pb2.ContextUnit:
        del metadata, wait_for_ready, timeout
        if not isinstance(request, contextunit_pb2.ContextUnit):
            raise TypeError("RegisterManifest requires a ContextUnit protobuf")
        self.request_payloads.append(dict(ContextUnit.from_protobuf(request).payload))
        outcome = self.outcomes.popleft()
        if isinstance(outcome, grpc.RpcError):
            raise outcome
        return outcome


class WorkerScheduleStub:
    def __init__(self, request_payloads: list[dict[str, object]]) -> None:
        self.request_payloads = request_payloads

    def RegisterSchedules(self, request: object, *, metadata: object, timeout: object) -> contextunit_pb2.ContextUnit:
        del metadata, timeout
        assert isinstance(request, contextunit_pb2.ContextUnit)
        self.request_payloads.append(dict(ContextUnit.from_protobuf(request).payload))
        return ContextUnit(payload={"registered_count": 0}).to_protobuf(contextunit_pb2)


class OfflineRouterChannel:
    """Network-free aio channel: each invoked RPC records its method and answers an empty ContextUnit."""

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self.methods: list[str] = []

    def rpc(self, method: str, *_args: object, **_kw: object) -> Callable[..., Awaitable[contextunit_pb2.ContextUnit]]:
        async def reply(*_call_args: object, **_call_kwargs: object) -> contextunit_pb2.ContextUnit:
            self.methods.append(method)
            return ContextUnit(payload={}).to_protobuf(contextunit_pb2)

        return reply

    unary_unary = unary_stream = stream_unary = stream_stream = rpc

    async def close(self) -> None:
        return None


class FailFastControl(StreamLoopControl):
    def wait(self, timeout: float) -> bool:
        raise AssertionError(f"bootstrap retried after {timeout}s")


_WORKER_WORKFLOW = (
    "worker:\n  mode: {mode}\n  workflows: [{{workflow_type: sync, task_queue: q, trigger: scheduled}}]\n"
)
_WORKER_SCHEDULE = '  schedules: [{id: nightly, workflow_type: sync, cron: "0 2 * * *", timezone: UTC}]\n'
_NO_SCHEDULES: list[dict[str, str]] = []
_WIRE_SCHEDULE = {"schedule_id": "nightly", "workflow_name": "sync", "cron": "0 2 * * *", "timezone": "UTC"}
_WORKER_SECTIONS = (
    pytest.param(
        _WORKER_WORKFLOW.format(mode="trigger-only") + _WORKER_SCHEDULE,
        [{"project_id": "retry-project", "schedules": [_WIRE_SCHEDULE], "mode": "replace"}],
        id="enabled-wire-keys-replace",
    ),
    pytest.param(
        _WORKER_WORKFLOW.format(mode="trigger-only"),
        [{"project_id": "retry-project", "schedules": _NO_SCHEDULES, "mode": "replace"}],
        id="enabled-empty-replace",
    ),
    pytest.param(_WORKER_WORKFLOW.format(mode="disabled") + _WORKER_SCHEDULE, [], id="disabled-no-call"),
)


@pytest.fixture
def worker_payloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, object]]]:
    """Record RegisterSchedules payloads at the Worker gRPC boundary; fail fast instead of retrying."""
    payloads: list[dict[str, object]] = []

    def worker_stub_factory(_bound_channel: object) -> WorkerScheduleStub:
        return WorkerScheduleStub(payloads)

    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-platform-secret")
    monkeypatch.setenv("CU_WORKER_GRPC_URL", "worker:50052")  # explicit host skips Redis discovery
    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel_sync", RouterChannel)
    monkeypatch.setattr("contextunity.core.worker_pb2_grpc.WorkerServiceStub", worker_stub_factory)
    monkeypatch.setattr(time, "sleep", FailFastControl().wait)
    _ = reset_core_config()
    yield payloads
    set_worker_bindings(None)
    reset_project_identity()
    _ = reset_core_config()


def _write_manifest(path: Path, worker_section: str = "") -> None:
    path.write_text(
        """\
apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: retry-project
  name: RetryProject
services:
  router:
    enabled: true
  brain:
    enabled: false
  worker:
    enabled: false
  shield:
    enabled: false
router:
  default_graph: main
  graph:
    main:
      id: retry-project
      template: yaml:retrieval_augmented
      config_ref: router/retry.yaml
  config:
    allowed_tools: []
    models_ref: router/models.yaml
    prompts_ref: router/prompts/
observability:
  health_probe: true
  readiness_check_mode: stream
  expected_tools: []
  tracing:
    transport: disabled
"""
        + worker_section
    )


@pytest.mark.parametrize(
    ("status", "expects_deadline_context"),
    (
        pytest.param(grpc.StatusCode.DEADLINE_EXCEEDED, True, id="deadline-exceeded"),
        pytest.param(grpc.StatusCode.UNAVAILABLE, False, id="generic-rpc-error"),
    ),
)
def test_register_and_start_retries_router_registration_errors(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    status: grpc.StatusCode,
    expects_deadline_context: bool,
) -> None:
    manifest_path = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest_path)
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-platform-secret")
    retry_delays: list[float] = []
    request_payloads: list[dict[str, object]] = []
    channel = RouterChannel()
    outcomes: deque[grpc.RpcError | contextunit_pb2.ContextUnit] = deque(
        [
            *(RouterRpcError(status, "router failure") for _ in range(7)),
            ContextUnit(payload={"registered_tools": []}).to_protobuf(contextunit_pb2),
        ]
    )

    def open_router_channel(router_url: str) -> RouterChannel:
        assert router_url == "dns:///router"
        return channel

    def router_stub_factory(bound_channel: object) -> RouterRegistrationStub:
        return RouterRegistrationStub(bound_channel, outcomes, request_payloads)

    def record_retry_delay(delay_seconds: float) -> None:
        retry_delays.append(delay_seconds)

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel_sync", open_router_channel)
    monkeypatch.setattr("contextunity.core.router_pb2_grpc.RouterServiceStub", router_stub_factory)
    monkeypatch.setattr(time, "sleep", record_retry_delay)

    with caplog.at_level("ERROR"):
        result = bootstrap_api.register_and_start(
            config=ProjectBootstrapConfig(
                manifest_path=str(manifest_path),
                router_url="dns:///router",
            ),
            background=False,
            start_executor=False,
            graceful_fallback=False,
        )

    assert result is None
    assert retry_delays == [15, 30, 60, 120, 240, 300, 300]
    assert len(request_payloads) == 8
    assert all("bundle" in payload for payload in request_payloads)
    assert channel.closed is True
    assert f"gRPC {status.name}: router failure" in caplog.text
    if expects_deadline_context:
        assert "Timeout while registering manifest with Router" in caplog.text
        assert "client deadline" in caplog.text
        assert "service availability" in caplog.text
    else:
        assert "Timeout while registering manifest with Router" not in caplog.text


@pytest.mark.parametrize(("worker_section", "expected_payloads"), _WORKER_SECTIONS)
def test_sync_bootstrap_replaces_worker_schedules_only_when_worker_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    worker_payloads: list[dict[str, object]],
    worker_section: str,
    expected_payloads: list[dict[str, object]],
) -> None:
    manifest_path = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest_path, worker_section)
    outcomes: deque[grpc.RpcError | contextunit_pb2.ContextUnit] = deque(
        [ContextUnit(payload={"registered_tools": []}).to_protobuf(contextunit_pb2)]
    )

    def router_stub_factory(bound_channel: object) -> RouterRegistrationStub:
        return RouterRegistrationStub(bound_channel, outcomes, [])

    monkeypatch.setattr("contextunity.core.router_pb2_grpc.RouterServiceStub", router_stub_factory)

    result = bootstrap_api.register_and_start(
        config=ProjectBootstrapConfig(manifest_path=str(manifest_path), router_url="dns:///router"),
        background=False,
        start_executor=False,
        graceful_fallback=False,
    )

    assert result is None
    assert not outcomes
    assert worker_payloads == expected_payloads


@pytest.mark.asyncio
@pytest.mark.parametrize(("worker_section", "expected_payloads"), _WORKER_SECTIONS)
async def test_runtime_bootstrap_replaces_worker_schedules_only_when_worker_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    worker_payloads: list[dict[str, object]],
    worker_section: str,
    expected_payloads: list[dict[str, object]],
) -> None:
    manifest_path = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest_path, worker_section)
    manifest = ContextUnityProject.model_validate(yaml.safe_load(manifest_path.read_text()))
    set_worker_bindings(ArtifactGenerator(manifest).generate_worker_bindings())
    set_project_identity(project_id="retry-project", allowed_tenants=("retry-project",))
    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", OfflineRouterChannel)
    router_client = RouterClient(host="router:50051")
    backend = HmacBackend(project_id="retry-project", project_secret="test-platform-secret")
    shield_and_delivery = (None, False, "", backend, None, ("retry-project",), 0, 0, 0)
    await bootstrap_runtime_loop(
        router_client, "dns:///router", "retry-project", {}, [], None, *shield_and_delivery, FailFastControl()
    )

    assert isinstance(router_client.channel, OfflineRouterChannel)
    assert router_client.channel.methods == ["/contextunity.router.RouterService/RegisterManifest"]
    assert worker_payloads == expected_payloads

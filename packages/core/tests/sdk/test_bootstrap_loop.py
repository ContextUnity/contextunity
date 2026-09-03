"""Public Router-registration retry behavior."""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.sdk.bootstrap import api as bootstrap_api
from contextunity.core.sdk.config import ProjectBootstrapConfig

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
    def __init__(self) -> None:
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


def _write_manifest(path: Path) -> None:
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
    policy:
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

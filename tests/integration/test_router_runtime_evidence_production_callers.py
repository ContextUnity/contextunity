"""Public Dispatcher execution and terminal-writer composition coverage."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Generator, Iterable
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock, Thread
from typing import Literal

import pytest
from contextunity.core import ContextToken, ProjectBound, contextunit_pb2, get_signing_backend
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.sdk.types import TerminalTraceWire
from contextunity.core.signing import reset_signing_backend
from contextunity.router.core.config import RouterConfig, get_core_config, set_core_config
from contextunity.router.core.config.observability import ExporterProfile, ObservabilityExportSettings
from contextunity.router.modules.observability import external_telemetry_runtime
from contextunity.router.modules.observability.run_evidence import TerminalReason
from contextunity.router.service.execution_ports import default_dispatcher_execution_ports
from contextunity.router.service.mixins.execution.execution_trace_finalization import terminal_trace_wire
from contextunity.router.service.mixins.execution.runtime_evidence_setup import get_active_run_recorder

from tests.integration.router_runtime_evidence_production_support import (
    CALLER_PATHS,
    GRAPH_ID,
    PROJECT_ID,
    SECRET_CANARY,
    TENANT_ID,
    TRACE_ID,
    BrainCapture,
    CallerPath,
    FailureMode,
    Graph,
    ServicerContext,
    execution_ports,
    request,
    run_success,
    run_terminal_failure,
    server,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def gate_on() -> Iterable[None]:
    previous = get_core_config()
    set_core_config(
        RouterConfig(runtime_evidence_v1=True, security=SharedSecurityConfig(platform_secret="bootstrap-secret"))
    )
    try:
        yield
    finally:
        set_core_config(previous)


@pytest.fixture(autouse=True)
def configured_signing_backend(gate_on: Iterable[None]) -> Generator[None, None, None]:
    _ = gate_on
    get_signing_backend(project_id=PROJECT_ID)
    try:
        yield
    finally:
        reset_signing_backend()


@pytest.mark.asyncio
@pytest.mark.parametrize("path", CALLER_PATHS)
async def test_register_manifest_execution_submits_one_terminal_trace(path: CallerPath) -> None:
    capture = BrainCapture()
    await run_success(await server(execution_ports(graph=Graph(failure=None), capture=capture)), path)
    assert capture.access_calls == 1
    assert capture.resolution_calls == 1
    assert len(capture.records) == 1
    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_status == "succeeded"
    assert snapshot.terminal_reason is TerminalReason.VERIFIED_SUCCESS
    assert snapshot.identity.graph_id == GRAPH_ID
    assert get_active_run_recorder() is None


@pytest.mark.asyncio
async def test_stream_agent_preserves_progress_brain_event_result_order_and_submits_once() -> None:
    capture = BrainCapture()
    dispatcher = await server(execution_ports(graph=Graph(failure=None), capture=capture))
    responses: list[contextunit_pb2.ContextUnit] = []
    async for response in dispatcher.StreamAgent(request("stream_agent"), ServicerContext()):
        responses.append(response)
        if response.payload["event_type"] == "result":
            assert len(capture.records) == 1
        else:
            assert capture.records == []
    assert [response.payload["event_type"] for response in responses] == [
        "progress",
        "brain_event",
        "progress",
        "result",
    ]
    assert responses[0].payload["node"] == "node_1"
    assert responses[1].payload["event"] == {"provider": "brain", "evidence_ref": "brain:retrieval:17"}
    assert responses[-1].payload["answer"] == "stream-ok"


@pytest.mark.asyncio
async def test_denied_execution_does_not_resolve_or_submit_terminal_trace() -> None:
    capture = BrainCapture()
    dispatcher = await server(replace(default_dispatcher_execution_ports(), terminal_writer=capture.write))
    unauthorized = ContextToken(
        token_id="unauthorized-token",
        user_id="user-1",
        project_binding=ProjectBound(PROJECT_ID),
        allowed_tenants=("tenant-1",),
    )
    set_auth_context(VerifiedAuthContext.from_token(unauthorized, "unauthorized-token"))
    try:
        response = await dispatcher.ExecuteAgent(request("execute_agent"), ServicerContext())
    finally:
        reset_auth_context()
    assert response.payload["error_type"] == "permission_denied"
    assert capture.records == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", CALLER_PATHS)
@pytest.mark.parametrize(
    ("failure_mode", "expected_exception", "terminal_status"),
    ((None, None, "succeeded"), ("error", None, "failed"), ("cancel", asyncio.CancelledError, "cancelled")),
)
async def test_exporter_failure_cannot_invalidate_terminal_writer_submission(
    path: CallerPath,
    failure_mode: FailureMode | None,
    expected_exception: type[BaseException] | None,
    terminal_status: Literal["succeeded", "failed", "cancelled"],
) -> None:
    request_count = 0
    request_bodies: list[bytes] = []
    request_received = Event()
    request_lock = Lock()

    class RejectingExporterHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            nonlocal request_count
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            with request_lock:
                request_count += 1
                request_bodies.append(body)
                request_received.set()
            self.send_response(503)
            self.end_headers()

        def log_message(self, format: str, *_args: object) -> None:
            _ = format

    exporter_server = ThreadingHTTPServer(("127.0.0.1", 0), RejectingExporterHandler)
    exporter_thread = Thread(target=exporter_server.serve_forever, daemon=True)
    exporter_thread.start()
    profile = ExporterProfile(
        profile_id="router-failure",
        transport="otlp_http",
        endpoint=f"http://localhost:{exporter_server.server_port}/v1/traces",
        allowed_projects=(PROJECT_ID,),
        queue_size=2,
        batch_size=1,
        max_export_attempts=2,
        timeout_seconds=0.1,
        flush_timeout_seconds=0.5,
        circuit_failure_threshold=1,
        allow_insecure_localhost=True,
    )
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            security=SharedSecurityConfig(platform_secret="bootstrap-secret"),
            observability_export=ObservabilityExportSettings(profiles=(profile,)),
        )
    )
    capture = BrainCapture()
    try:
        await external_telemetry_runtime.shutdown_external_telemetry()
        dispatcher = await server(
            execution_ports(graph=Graph(failure=failure_mode), capture=capture),
            observability={"tracing": {"transport": "exporter_profile", "profile_id": profile.profile_id}},
        )
        if failure_mode is None:
            await run_success(dispatcher, path)
        elif expected_exception is None:
            await run_terminal_failure(dispatcher, path)
        else:
            with pytest.raises(expected_exception):
                await run_terminal_failure(dispatcher, path)
    finally:
        await external_telemetry_runtime.shutdown_external_telemetry()
        exporter_server.shutdown()
        exporter_thread.join(timeout=1)
    assert len(capture.records) == 1
    assert capture.records[0].snapshot.terminal_status == terminal_status
    assert request_received.is_set()
    assert request_count == profile.max_export_attempts
    assert len(request_bodies) == profile.max_export_attempts
    assert SECRET_CANARY.encode() not in b"".join(request_bodies)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", CALLER_PATHS)
@pytest.mark.parametrize(
    ("failure_mode", "expected_exception", "terminal_status", "terminal_reason"),
    (
        ("cancel", asyncio.CancelledError, "cancelled", TerminalReason.CANCELLED),
        ("error", None, "failed", TerminalReason.FAILED),
    ),
)
async def test_failure_and_cancellation_cleanup_after_terminal_writer_submission(
    path: CallerPath,
    failure_mode: FailureMode,
    expected_exception: type[BaseException] | None,
    terminal_status: Literal["cancelled", "failed"],
    terminal_reason: TerminalReason,
) -> None:
    capture = BrainCapture()
    dispatcher = await server(execution_ports(graph=Graph(failure=failure_mode), capture=capture))
    if expected_exception is None:
        await run_terminal_failure(dispatcher, path)
    else:
        with pytest.raises(expected_exception):
            await run_terminal_failure(dispatcher, path)
    assert len(capture.records) == 1
    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_status == terminal_status
    assert snapshot.terminal_reason is terminal_reason
    wire: TerminalTraceWire = terminal_trace_wire(snapshot, agent_id=GRAPH_ID, session_id=None, user_id="user-1")
    assert set(wire) == {
        "schema_version",
        "trace_id",
        "graph_run_id",
        "tenant_id",
        "agent_id",
        "session_id",
        "user_id",
        "project_id",
        "source_scope_path",
        "graph_name",
        "terminal_status",
        "terminal_reason",
        "duration_ms",
        "steps",
        "usage",
        "prompt_evidence",
        "provenance",
        "security_flags",
        "control_evidence",
        "registration_hash",
        "digest",
    }
    assert wire["schema_version"] == "contextunity.execution-trace/v1"
    assert wire["trace_id"] == str(TRACE_ID)
    assert wire["graph_run_id"] == str(snapshot.identity.run_id)
    assert wire["tenant_id"] == TENANT_ID and wire["agent_id"] == GRAPH_ID and wire["session_id"] is None
    assert wire["user_id"] == "user-1" and wire["project_id"] == PROJECT_ID and wire["graph_name"] == GRAPH_ID
    assert wire["terminal_status"] == terminal_status and wire["terminal_reason"] == terminal_reason.value
    assert wire["duration_ms"] == snapshot.duration_ms and wire["steps"] == []
    assert wire["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0}
    assert wire["prompt_evidence"] == []
    assert wire["provenance"] == ["router:secured-execution", "auth:verified-token", "auth:delegated-token"]
    assert wire["security_flags"] == ["auth:verified", "shield:not-evaluated"]
    assert wire.get("control_evidence") == {
        "node_attempts": 0,
        "failed_node_attempts": 0,
        "model_attempts": 0,
        "failed_model_attempts": 0,
        "tool_attempts": 0,
        "failed_tool_attempts": 0,
        "graph_cycles": 0,
        "contribution_refs": [],
        "invalid_contribution_refs": [],
        "fault_refs": [],
        "effect_receipt_refs": [],
        "effect_receipts": [],
        "fan_in_refs": [],
        "graph_cycle_refs": [],
        "chronos_decisions": [],
        "brain_reads": [],
    }
    registration_hash = snapshot.identity.registration_hash
    assert registration_hash is not None and wire.get("registration_hash") == registration_hash.value
    assert len(wire["digest"]) == 64
    assert SECRET_CANARY not in json.dumps(wire, sort_keys=True)
    assert get_active_run_recorder() is None


pytestmark = pytest.mark.ordinary

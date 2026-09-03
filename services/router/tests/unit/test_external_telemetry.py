from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.trace.v1.trace_pb2 import Span
from pydantic import SecretStr, ValidationError
from unit.external_telemetry_test_support import (
    RAW_PROMPT_CANARY,
    RAW_RESPONSE_CANARY,
    redacted_model_io_projection,
)

from contextunity.router.core.config.observability import (
    ExecutionTraceArtifactLifecycleProfile,
    ExporterProfile,
    ObservabilityExportSettings,
    ProtectedModelIOSettings,
)
from contextunity.router.modules.observability import otlp_profile as otlp_profile_module
from contextunity.router.modules.observability.external_telemetry import (
    SafeExportSpan,
    SafeModelIOProjection,
    SafeTraceExport,
    TelemetryTransportSelection,
    resolve_transport_selection,
    validate_oss_direct_registration_set,
)
from contextunity.router.modules.observability.otlp_profile import (
    ExporterPipelineRegistry,
    ExporterProfilePipeline,
    OtlpHttpTraceExporterClient,
)

OTLP_AUTH_CANARY = "Basic " + "otlp-credential-canary"


def _profile(
    profile_id: str = "otlp_a",
    *,
    projects: tuple[str, ...] = ("project-a",),
    queue_size: int = 2,
    failure_threshold: int = 2,
    max_attempts: int = 2,
) -> ExporterProfile:
    return ExporterProfile(
        profile_id=profile_id,
        transport="otlp_http",
        endpoint="https://otlp.example/api/public/otel/v1/traces",
        allowed_projects=projects,
        queue_size=queue_size,
        batch_size=1,
        circuit_failure_threshold=failure_threshold,
        max_export_attempts=max_attempts,
        timeout_seconds=0.1,
        flush_timeout_seconds=0.5,
    )


def _record(
    project_id: str = "project-a",
    *,
    model_io: SafeModelIOProjection | None = None,
) -> SafeTraceExport:
    return SafeTraceExport(
        trace_id="10000000-0000-4000-8000-000000000001",
        run_id="10000000-0000-4000-8000-000000000002",
        tenant_id="tenant-a",
        project_id=project_id,
        agent_id="router:planner",
        session_id="session-a",
        graph_name="main",
        registration_hash="d" * 64,
        terminal_status="succeeded",
        terminal_reason="verified_success",
        duration_ms=10,
        input_tokens=3,
        output_tokens=2,
        cost_micros=1,
        spans=(
            SafeExportSpan(
                attempt_id="10000000-0000-4000-8000-000000000003",
                kind="node",
                name="planner",
                status="succeeded",
                duration_ms=8,
                input_tokens=0,
                output_tokens=0,
                cost_micros=0,
            ),
            SafeExportSpan(
                attempt_id="10000000-0000-4000-8000-000000000004",
                parent_attempt_id="10000000-0000-4000-8000-000000000003",
                kind="model",
                name="openai/retry-1",
                status="failed",
                duration_ms=1,
                input_tokens=0,
                output_tokens=0,
                cost_micros=0,
                error_code="provider_timeout",
            ),
            SafeExportSpan(
                attempt_id="10000000-0000-4000-8000-000000000005",
                parent_attempt_id="10000000-0000-4000-8000-000000000003",
                kind="model",
                name="openai/gpt-test",
                status="succeeded",
                duration_ms=5,
                input_tokens=3,
                output_tokens=2,
                cost_micros=1,
                provider_details=ProviderUsageDetails(
                    schema_id="openai.responses.usage/v1",
                    values={
                        "openai.cached_input_tokens": 2,
                        "openai.accepted_prediction_output_tokens": 1,
                    },
                ),
                model_io=model_io,
            ),
            SafeExportSpan(
                attempt_id="10000000-0000-4000-8000-000000000006",
                parent_attempt_id="10000000-0000-4000-8000-000000000003",
                kind="tool",
                name="search",
                status="cancelled",
                duration_ms=1,
                input_tokens=0,
                output_tokens=0,
                cost_micros=0,
                error_code="cancelled",
            ),
        ),
    )


@pytest.mark.ordinary
def test_safe_export_record_rejects_raw_content_without_echoing_it() -> None:
    raw_sentinel = "RAW_PROMPT_SENTINEL_must_not_enter_export_errors"
    payload = _record().model_dump(mode="python")
    payload["prompt"] = raw_sentinel

    with pytest.raises(ValidationError) as error:
        SafeTraceExport.model_validate(payload)

    assert raw_sentinel not in str(error.value)


@pytest.mark.ordinary
def test_protected_model_io_defaults_hard_disabled() -> None:
    settings = ObservabilityExportSettings()

    assert settings.protected_model_io.protector == "disabled"
    assert settings.protected_model_io.lifecycle_profiles == ()


@pytest.mark.ordinary
def test_shield_protector_requires_and_resolves_allowlisted_lifecycle() -> None:
    lifecycle = ExecutionTraceArtifactLifecycleProfile(
        profile_id="trace-artifacts-standard",
        hot_for_days=7,
        archive_after_days=7,
        purge_after_days=365,
        offload_profile_id="protected-trace-archive",
    )
    settings = ProtectedModelIOSettings(
        protector="shield_rpc",
        lifecycle_profiles=(lifecycle,),
    )

    assert settings.lifecycle_profile("trace-artifacts-standard") == lifecycle
    with pytest.raises(ValueError, match="unknown artifact lifecycle"):
        settings.lifecycle_profile("project-controlled")
    with pytest.raises(ValidationError, match="requires lifecycle profiles"):
        ProtectedModelIOSettings(protector="shield_rpc")


@pytest.mark.ordinary
def test_lifecycle_rejects_early_purge_and_legal_hold_purge() -> None:
    with pytest.raises(ValidationError, match="cannot precede"):
        ExecutionTraceArtifactLifecycleProfile(
            profile_id="bad",
            hot_for_days=7,
            purge_after_days=1,
        )
    with pytest.raises(ValidationError, match="legal-hold"):
        ExecutionTraceArtifactLifecycleProfile(
            profile_id="held",
            hot_for_days=7,
            purge_after_days=365,
            legal_hold=True,
        )


@pytest.mark.ordinary
def test_profile_rejects_credentials_in_endpoint_and_insecure_remote_http() -> None:
    with pytest.raises(ValidationError, match="credentials"):
        ExporterProfile(
            profile_id="bad",
            transport="otlp_http",
            endpoint="https://user:secret@example.com/v1/traces",
            allowed_projects=("project-a",),
        )
    with pytest.raises(ValidationError, match="HTTPS"):
        ExporterProfile(
            profile_id="bad",
            transport="otlp_http",
            endpoint="http://example.com/v1/traces",
            allowed_projects=("project-a",),
        )
    with pytest.raises(ValidationError, match="egress policy"):
        ExporterProfile(
            profile_id="bad",
            transport="otlp_http",
            endpoint="https://169.254.169.254/v1/traces",
            allowed_projects=("project-a",),
        )
    with pytest.raises(ValidationError):
        ExporterProfile(
            profile_id="empty",
            transport="otlp_http",
            endpoint="https://example.com/v1/traces",
            allowed_projects=(),
        )


@pytest.mark.ordinary
def test_real_otlp_client_rejects_dns_resolving_to_private_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def private_resolver(
        host: str,
        port: int,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[tuple[int, int, int, str, tuple[str, int]]]:
        _ = host, port, family, type, proto, flags
        return [(2, 1, 6, "", ("10.0.0.9", 443))]

    monkeypatch.setattr(
        otlp_profile_module,
        "getaddrinfo",
        private_resolver,
    )
    with pytest.raises(ValueError, match="egress policy"):
        OtlpHttpTraceExporterClient(_profile(), None)


@pytest.mark.ordinary
def test_otlp_connection_uses_checked_ip_without_second_dns_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolver_calls = 0
    captured: dict[str, object] = {}

    def rebinding_resolver(*_args: object, **_kwargs: object) -> list[object]:
        nonlocal resolver_calls
        resolver_calls += 1
        address = "93.184.216.34" if resolver_calls == 1 else "10.0.0.9"
        return [(2, 1, 6, "", (address, 443))]

    class FakeExporter:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

        def shutdown(self) -> None:
            return

    monkeypatch.setattr(otlp_profile_module, "getaddrinfo", rebinding_resolver)
    monkeypatch.setattr(otlp_profile_module, "OTLPSpanExporter", FakeExporter)
    client = OtlpHttpTraceExporterClient(_profile(), None)
    try:
        assert captured["endpoint"] == "https://93.184.216.34/api/public/otel/v1/traces"
        session = captured["session"]
        assert isinstance(session, otlp_profile_module.Session)
        assert session.trust_env is False
        assert session.max_redirects == 0
        assert session.headers["Host"] == "otlp.example"
        assert resolver_calls == 1
    finally:
        client.shutdown()


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_real_otlp_http_client_exports_redacted_model_io_as_protobuf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: dict[str, object] = {}
    bodies: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            received["path"] = self.path
            received["authorization"] = self.headers.get("Authorization")
            received["content_type"] = self.headers.get("Content-Type")
            bodies.append(self.rfile.read(length))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *_args: object) -> None:
            _ = format

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("CU_TEST_OTLP_AUTH", OTLP_AUTH_CANARY)
    profile = ExporterProfile(
        profile_id="local",
        transport="otlp_http",
        endpoint=f"http://localhost:{server.server_port}/v1/traces",
        credential_env="CU_TEST_OTLP_AUTH",
        allowed_projects=("project-a",),
        allow_insecure_localhost=True,
    )
    projection = await redacted_model_io_projection()
    client = OtlpHttpTraceExporterClient(profile, OTLP_AUTH_CANARY)
    try:
        client.export(_record(model_io=projection))
    finally:
        client.shutdown()
        server.shutdown()
        thread.join(timeout=1)

    assert received["path"] == "/v1/traces"
    assert received["authorization"] == OTLP_AUTH_CANARY
    assert received["content_type"] == "application/x-protobuf"
    assert bodies
    body = b"".join(bodies)
    assert b"contextunity.gen_ai.usage.provider.openai.cached_input_tokens" in body
    assert b"contextunity.gen_ai.usage.provider.openai.accepted_prediction_output_tokens" in body
    assert b"contextunity.registration_hash" in body
    assert b"contextunity.session_id" in body
    assert b"contextunity.user_id" not in body
    assert OTLP_AUTH_CANARY.encode() not in body
    assert RAW_PROMPT_CANARY.encode() not in body
    assert RAW_RESPONSE_CANARY.encode() not in body

    exported_spans: list[Span] = []
    for raw_request in bodies:
        request = ExportTraceServiceRequest()
        request.ParseFromString(raw_request)
        for resource_spans in request.resource_spans:
            for scope_spans in resource_spans.scope_spans:
                exported_spans.extend(scope_spans.spans)
    assert {span.name for span in exported_spans} == {
        "graph/main",
        "node/planner",
        "model/openai/retry-1",
        "model/openai/gpt-test",
        "tool/search",
    }
    model_span = next(span for span in exported_spans if span.name == "model/openai/gpt-test")
    attributes = {attribute.key: attribute.value for attribute in model_span.attributes}
    assert attributes["gen_ai.usage.input_tokens"].int_value == 3
    assert attributes["gen_ai.usage.output_tokens"].int_value == 2
    assert attributes["gen_ai.usage.total_tokens"].int_value == 5
    assert attributes["contextunity.gen_ai.cost_micros"].int_value == 1
    assert attributes["contextunity.gen_ai.cost_usd"].double_value == 0.000001
    assert (
        attributes["contextunity.gen_ai.usage.provider.openai.cached_input_tokens"].int_value == 2
    )
    assert json.loads(attributes["gen_ai.input.messages"].string_value) == [
        {
            "role": "user",
            "content_kind": "text",
            "content": "Please email [redacted] about the private report.",
        }
    ]
    assert json.loads(attributes["gen_ai.output.messages"].string_value) == [
        {
            "role": "assistant",
            "content_kind": "text",
            "content": "The private report was sent to [redacted].",
        }
    ]
    assert (
        attributes["contextunity.model_io.redaction_policy_version"].string_value
        == "contextunity.model-io-external-redaction/v1"
    )
    retry_span = next(span for span in exported_spans if span.name == "model/openai/retry-1")
    retry_attributes = {attribute.key: attribute.value for attribute in retry_span.attributes}
    assert retry_attributes["contextunity.error_code"].string_value == "provider_timeout"


@pytest.mark.ordinary
def test_oss_direct_posture_rejects_a_second_registered_project() -> None:
    settings = ObservabilityExportSettings(
        single_project_oss_direct=True,
        single_project_id="project-a",
        oss_direct_allowed_hosts=("otlp.example",),
    )
    validate_oss_direct_registration_set(settings, {"project-a"})
    with pytest.raises(ValueError, match="multiple projects"):
        validate_oss_direct_registration_set(settings, {"project-a", "project-b"})


@pytest.mark.inproc
def test_real_otlp_http_rejection_is_reported_to_profile_circuit() -> None:
    class RejectHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            _ = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(401)
            self.end_headers()

        def log_message(self, format: str, *_args: object) -> None:
            _ = format

    server = ThreadingHTTPServer(("127.0.0.1", 0), RejectHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = ExporterProfile(
        profile_id="rejecting",
        transport="otlp_http",
        endpoint=f"http://localhost:{server.server_port}/v1/traces",
        allowed_projects=("project-a",),
        allow_insecure_localhost=True,
    )
    client = OtlpHttpTraceExporterClient(profile, None)
    try:
        with pytest.raises(RuntimeError, match="rejected"):
            client.export(_record())
    finally:
        client.shutdown()
        server.shutdown()
        thread.join(timeout=1)


@pytest.mark.ordinary
def test_transport_resolution_is_profile_allowlisted_and_has_no_fallback() -> None:
    settings = ObservabilityExportSettings(profiles=(_profile(),))
    selection = resolve_transport_selection(
        project_id="project-a",
        project_config={
            "observability": {
                "tracing": {
                    "transport": "exporter_profile",
                    "profile_id": "otlp_a",
                    "sample_ratio": 0.5,
                }
            }
        },
        settings=settings,
    )
    assert selection.profile == _profile()
    assert selection.sample_ratio == 0.5

    with pytest.raises(ValueError, match="unknown exporter profile"):
        resolve_transport_selection(
            project_id="project-a",
            project_config={
                "observability": {
                    "tracing": {
                        "transport": "exporter_profile",
                        "profile_id": "missing",
                    }
                }
            },
            settings=settings,
        )
    with pytest.raises(ValueError, match="cannot widen"):
        resolve_transport_selection(
            project_id="project-a",
            project_config={
                "observability": {
                    "tracing": {
                        "transport": "exporter_profile",
                        "profile_id": "narrow",
                        "sample_ratio": 0.5,
                    }
                }
            },
            settings=ObservabilityExportSettings(
                profiles=(_profile("narrow").model_copy(update={"sample_ratio": 0.25}),)
            ),
        )
    with pytest.raises(ValueError, match="not allowed"):
        resolve_transport_selection(
            project_id="project-b",
            project_config={
                "observability": {
                    "tracing": {
                        "transport": "exporter_profile",
                        "profile_id": "otlp_a",
                    }
                }
            },
            settings=settings,
        )


@dataclass
class _FakeClient:
    fail: bool = False
    records: list[SafeTraceExport] = field(default_factory=list)
    closed: bool = False
    exported: threading.Event = field(default_factory=threading.Event)

    def export(self, record: SafeTraceExport) -> None:
        if self.fail:
            raise TimeoutError("raw backend text must not escape")
        self.records.append(record)
        self.exported.set()

    def shutdown(self) -> None:
        self.closed = True


async def _wait_for_export(client: _FakeClient) -> None:
    assert await asyncio.to_thread(client.exported.wait, 0.5)


class _CircuitOpenedHandler(logging.Handler):
    def __init__(self, observed: threading.Event) -> None:
        super().__init__()
        self.observed = observed

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage().startswith("Optional OTLP export failed"):
            self.observed.set()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_registry_isolates_profiles_and_rejects_cross_project_records() -> None:
    clients: dict[str, _FakeClient] = {}
    created = {"a": threading.Event(), "b": threading.Event()}

    def factory(profile: ExporterProfile, credential: str | None) -> _FakeClient:
        assert credential is None
        client = _FakeClient()
        clients[profile.profile_id] = client
        created[profile.profile_id].set()
        return client

    registry = ExporterPipelineRegistry(client_factory=factory)
    profile_a = _profile("a", projects=("project-a",))
    profile_b = _profile("b", projects=("project-b",))
    selection_a = TelemetryTransportSelection(
        transport="exporter_profile",
        project_id="project-a",
        profile=profile_a,
    )
    selection_b = TelemetryTransportSelection(
        transport="exporter_profile",
        project_id="project-b",
        profile=profile_b,
    )

    try:
        assert registry.emit(selection_a, _record("project-a")) == "accepted"
        assert registry.emit(selection_a, _record("project-a")) == "duplicate"
        assert registry.emit(selection_b, _record("project-b")) == "accepted"
        with pytest.raises(ValueError, match="does not match"):
            registry.emit(selection_a, _record("project-b"))
        assert await asyncio.to_thread(created["a"].wait, 0.5)
        assert await asyncio.to_thread(created["b"].wait, 0.5)
        await _wait_for_export(clients["a"])
        await _wait_for_export(clients["b"])
    finally:
        await registry.shutdown()

    assert [record.project_id for record in clients["a"].records] == ["project-a"]
    assert [record.project_id for record in clients["b"].records] == ["project-b"]
    assert clients["a"].closed is True
    assert clients["b"].closed is True


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_oss_direct_credential_rotation_creates_isolated_clients() -> None:
    credentials: list[str | None] = []
    clients: list[_FakeClient] = []
    created: asyncio.Queue[_FakeClient] = asyncio.Queue()

    def factory(_profile: ExporterProfile, credential: str | None) -> _FakeClient:
        credentials.append(credential)
        client = _FakeClient()
        clients.append(client)
        created.put_nowait(client)
        return client

    profile = _profile("oss_direct")
    registry = ExporterPipelineRegistry(client_factory=factory)
    first = TelemetryTransportSelection(
        transport="oss_direct",
        project_id="project-a",
        profile=profile,
        ephemeral_credential=SecretStr("credential-one"),
    )
    second = TelemetryTransportSelection(
        transport="oss_direct",
        project_id="project-a",
        profile=profile,
        ephemeral_credential=SecretStr("credential-two"),
    )

    try:
        assert registry.emit(first, _record()) == "accepted"
        first_client = await asyncio.wait_for(created.get(), 0.5)
        await _wait_for_export(first_client)
        rotated_record = _record().model_copy(
            update={
                "trace_id": "20000000-0000-4000-8000-000000000001",
                "run_id": "20000000-0000-4000-8000-000000000002",
            }
        )
        assert registry.emit(second, rotated_record) == "accepted"
        second_client = await asyncio.wait_for(created.get(), 0.5)
        await _wait_for_export(second_client)
    finally:
        await registry.shutdown()

    assert credentials == ["credential-one", "credential-two"]
    assert all(client.closed for client in clients)


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_dns_resolution_is_off_loop_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = threading.Event()
    release = threading.Event()
    circuit_opened = threading.Event()
    logger = logging.getLogger(otlp_profile_module.__name__)
    observer = _CircuitOpenedHandler(circuit_opened)

    def blocked_resolver(
        host: str,
        port: int,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[tuple[int, int, int, str, tuple[str, int]]]:
        _ = host, port, family, type, proto, flags
        entered.set()
        release.wait(timeout=1)
        raise OSError("resolver unavailable")

    monkeypatch.setattr(otlp_profile_module, "getaddrinfo", blocked_resolver)
    profile = _profile(max_attempts=1).model_copy(
        update={
            "timeout_seconds": 0.01,
            "flush_timeout_seconds": 0.05,
            "circuit_failure_threshold": 1,
        }
    )
    pipeline = ExporterProfilePipeline(profile)
    logger.addHandler(observer)
    try:
        assert pipeline.offer(_record()) == "accepted"
        assert await asyncio.to_thread(entered.wait, 0.5)
        release.set()
        assert await asyncio.to_thread(circuit_opened.wait, 0.5)
        assert pipeline.offer(_record()) == "circuit_open"
    finally:
        release.set()
        logger.removeHandler(observer)
        await pipeline.shutdown()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_c0_environment_credential_rotation_replaces_profile_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials: list[str | None] = []
    clients: list[_FakeClient] = []
    created: asyncio.Queue[_FakeClient] = asyncio.Queue()

    def factory(_profile: ExporterProfile, credential: str | None) -> _FakeClient:
        credentials.append(credential)
        client = _FakeClient()
        clients.append(client)
        created.put_nowait(client)
        return client

    monkeypatch.setenv("CU_TEST_ROTATING_OTLP", "credential-one")
    profile = _profile("rotating").model_copy(update={"credential_env": "CU_TEST_ROTATING_OTLP"})
    pipeline = ExporterProfilePipeline(profile, client_factory=factory)
    try:
        assert pipeline.offer(_record()) == "accepted"
        first_client = await asyncio.wait_for(created.get(), 0.5)
        await _wait_for_export(first_client)

        monkeypatch.setenv("CU_TEST_ROTATING_OTLP", "credential-two")
        rotated = _record().model_copy(
            update={
                "trace_id": "30000000-0000-4000-8000-000000000001",
                "run_id": "30000000-0000-4000-8000-000000000002",
            }
        )
        assert pipeline.offer(rotated) == "accepted"
        second_client = await asyncio.wait_for(created.get(), 0.5)
        await _wait_for_export(second_client)
    finally:
        await pipeline.shutdown()

    assert credentials == ["credential-one", "credential-two"]
    assert all(client.closed for client in clients)


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_shutdown_timeout_disables_future_offers_and_closes_client() -> None:
    entered = threading.Event()
    release = threading.Event()

    class BlockingClient(_FakeClient):
        def export(self, record: SafeTraceExport) -> None:
            entered.set()
            release.wait(timeout=1)
            super().export(record)

        def shutdown(self) -> None:
            release.set()
            super().shutdown()

    client = BlockingClient()
    profile = _profile().model_copy(update={"timeout_seconds": 0.01, "flush_timeout_seconds": 0.01})
    pipeline = ExporterProfilePipeline(
        profile,
        client_factory=lambda _profile, _credential: client,
        credential_override=SecretStr("ephemeral-secret"),
    )
    assert pipeline.offer(_record()) == "accepted"
    assert await asyncio.to_thread(entered.wait, 0.5)
    await pipeline.shutdown()

    assert client.closed is True
    assert pipeline.offer(_record()) == "disabled"


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_profile_queue_full_is_bounded_and_non_blocking() -> None:
    entered = threading.Event()
    release = threading.Event()

    class BlockingClient(_FakeClient):
        def export(self, record: SafeTraceExport) -> None:
            entered.set()
            release.wait(timeout=1)
            super().export(record)

    client = BlockingClient()
    profile = _profile(queue_size=1)
    pipeline = ExporterProfilePipeline(profile, client_factory=lambda _p, _c: client)
    assert pipeline.offer(_record()) == "accepted"
    assert await asyncio.to_thread(entered.wait, 0.5)
    assert pipeline.offer(_record()) == "accepted"
    assert pipeline.offer(_record()) == "queue_full"
    release.set()
    await pipeline.shutdown()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_profile_failure_opens_only_its_circuit(caplog: pytest.LogCaptureFixture) -> None:
    client = _FakeClient(fail=True)
    circuit_opened = threading.Event()
    logger = logging.getLogger(otlp_profile_module.__name__)
    observer = _CircuitOpenedHandler(circuit_opened)
    profile = _profile(queue_size=4, failure_threshold=1, max_attempts=1)
    pipeline = ExporterProfilePipeline(profile, client_factory=lambda _p, _c: client)
    logger.addHandler(observer)
    try:
        assert pipeline.offer(_record()) == "accepted"
        assert await asyncio.to_thread(circuit_opened.wait, 0.5)
        assert pipeline.offer(_record()) == "circuit_open"
        assert "raw backend text" not in caplog.text
    finally:
        logger.removeHandler(observer)
        await pipeline.shutdown()

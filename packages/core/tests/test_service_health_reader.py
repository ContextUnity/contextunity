"""Public reader seam: validation and configuration stay local."""
# ruff: noqa: I001

from __future__ import annotations

import socket
import threading
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import UUID

import pytest

from contextunity.core.config import SharedConfig
from contextunity.core.discovery import ServiceInfo, discover_services
from contextunity.core.service_health import ServiceHealthTarget, reader as reader_module
from contextunity.core.service_health.grpc import GRPC_HEALTH_SERVICE_NAMES
from contextunity.core.service_health.reader import ServiceHealthReader

_READER_DEADLINE_SECONDS = 0.1
_RUNTIME = UUID("00000000-0000-4000-8000-000000000455")
_TARGET = ServiceHealthTarget(transport="grpc", health_service=GRPC_HEALTH_SERVICE_NAMES["worker"])


def _config() -> SharedConfig:
    return SharedConfig.model_validate(
        {"local_mode": True, "redis": {"enabled": True, "url": "redis://localhost:6379"}}
    )


def _row(
    *,
    endpoint: str,
    instance: str = "default",
    service: str = "worker",
    target: ServiceHealthTarget | None = None,
) -> ServiceInfo:
    return ServiceInfo(
        service=service,
        instance=instance,
        endpoint=endpoint,
        runtime_id=_RUNTIME,
        health_target=target or _TARGET,
    )


def _patch_discover(monkeypatch: pytest.MonkeyPatch, rows: list[ServiceInfo]) -> None:
    def discover(**_kwargs: object) -> list[ServiceInfo]:
        return list(rows)

    monkeypatch.setattr(reader_module, "discover_services", discover)


@contextmanager
def _http_server(handler: type[BaseHTTPRequestHandler]) -> Generator[int, None, None]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server_thread_exited = threading.Event()
    shutdown_thread_exited = threading.Event()

    def _serve() -> None:
        try:
            server.serve_forever(poll_interval=_READER_DEADLINE_SECONDS / 2)
        finally:
            server_thread_exited.set()

    def _shutdown() -> None:
        try:
            server.shutdown()
        finally:
            shutdown_thread_exited.set()

    thread = Thread(target=_serve, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        shutdown_thread = Thread(target=_shutdown, daemon=True)
        shutdown_thread.start()
        if not shutdown_thread_exited.wait(timeout=_READER_DEADLINE_SECONDS):
            raise AssertionError("HTTP test server shutdown did not return")
        if not server_thread_exited.wait(timeout=_READER_DEADLINE_SECONDS):
            raise AssertionError("HTTP test server thread did not exit")
        server.server_close()


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["8.8.8.8:80", "169.254.169.254:80", "0.0.0.0:80"])
async def test_reader_rejects_non_private_registry_endpoint_before_probe_io(
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    target = ServiceHealthTarget(transport="http", health_path="/healthz")
    _patch_discover(monkeypatch, [_row(endpoint=endpoint, service="forge", target=target)])
    reader = ServiceHealthReader(_config())
    views = await reader.read()
    assert len(views) == 1
    assert views[0].liveness == "unavailable"
    assert await reader.probe_endpoint(endpoint, target) == "unavailable"


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["", "localhost", "http://127.0.0.1:80", "127.0.0.1:80/healthz", "127.0.0.1:0"])
async def test_direct_probe_reports_a_malformed_endpoint_as_unavailable_without_raising(endpoint: str) -> None:
    assert await ServiceHealthReader(_config()).probe_endpoint(endpoint, _TARGET) == "unavailable"


@pytest.mark.asyncio
async def test_endpoint_resolution_uses_a_bounded_owned_resolver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    released = threading.Event()

    def _hanging_lookup(*_args: object, **_kwargs: object) -> list[object]:
        released.wait()
        return []

    monkeypatch.setattr(socket, "getaddrinfo", _hanging_lookup)
    _patch_discover(monkeypatch, [_row(endpoint="worker.internal:50052")])
    try:
        views = await ServiceHealthReader(_config()).read()
        assert views[0].liveness == "unavailable"
    finally:
        released.set()


@pytest.mark.asyncio
async def test_forge_health_probe_does_not_follow_redirects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redirected = False

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            nonlocal redirected
            if self.path == "/healthz":
                self.send_response(302)
                self.send_header("Location", "/redirected")
                self.end_headers()
                return
            redirected = True
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, format: str, *args: object) -> None:
            del format, args

    with _http_server(_Handler) as port:
        _patch_discover(
            monkeypatch,
            [
                _row(
                    endpoint=f"127.0.0.1:{port}",
                    service="forge",
                    target=ServiceHealthTarget(transport="http", health_path="/healthz"),
                )
            ],
        )
        views = await ServiceHealthReader(_config()).read()
    assert views[0].liveness == "not_serving"
    assert not redirected


def test_health_discovery_rejects_unbounded_or_invalid_result_ceiling() -> None:
    with pytest.raises(ValueError, match="max_results"):
        discover_services(max_results=0)
    with pytest.raises(ValueError, match="max_results"):
        discover_services(max_results=257)


@pytest.mark.asyncio
async def test_reader_gate_off_skips_discovery_and_reports_no_invented_registry_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _DiscoveryMustNotRun(BaseException):
        pass

    def _unexpected_discovery(**_kwargs: object) -> list[ServiceInfo]:
        raise _DiscoveryMustNotRun("a disabled Redis configuration must not discover services")

    monkeypatch.setattr(reader_module, "discover_services", _unexpected_discovery)
    defaults = SharedConfig()
    reader = ServiceHealthReader(
        defaults.model_copy(update={"redis": defaults.redis.model_copy(update={"enabled": False})})
    )
    assert await reader.read() == ()


pytestmark = pytest.mark.unit

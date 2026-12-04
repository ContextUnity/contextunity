"""Public ``contextunity status --json`` service-health contract."""

from __future__ import annotations

import json
import socket
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import MappingProxyType
from typing import Literal, Mapping, Protocol, override, runtime_checkable
from uuid import UUID

import grpc
import pytest
from contextunity.cli import config as cli_config
from contextunity.cli.config import CliConfig
from contextunity.cli.main import app
from contextunity.core.config import SharedConfig
from contextunity.core.narrowing import object_attr
from contextunity.core.service_health import (
    GRPC_HEALTH_SERVICE_NAMES,
    ServiceDegradationCode,
    ServiceDegradationSignal,
    ServiceDegradationSnapshot,
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health import reader as reader_module
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.redis import SnapshotReadResult
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from typer.testing import CliRunner

_WORKER_HEALTH_SERVICE = "contextunity.worker.WorkerService"
_PeerState = Literal["serving", "not_serving", "down"]
_RUNTIME_ID = UUID("00000000-0000-4000-8000-000000000455")
_WORKER_REGISTRY_KEY = "contextunity:services:worker:default"


@runtime_checkable
class _HealthRegistrar(Protocol):
    def __call__(self, servicer: health.HealthServicer, server: grpc.Server) -> None: ...


@dataclass
class _TemporaryRegistryClient:
    """Read-only Redis registry opened by production ``discover_services``."""

    records: Mapping[str, str]
    opened_urls: list[str] = field(default_factory=list)
    scan_requests: list[tuple[int, str, int]] = field(default_factory=list)
    get_requests: list[str] = field(default_factory=list)
    close_calls: int = 0

    def __post_init__(self) -> None:
        self.records = MappingProxyType(dict(self.records))

    def __call__(self, url: str) -> _TemporaryRegistryClient:
        self.opened_urls.append(url)
        return self

    def scan(
        self,
        *,
        cursor: int,
        match: str,
        count: int,
    ) -> tuple[int, list[str]]:
        self.scan_requests.append((cursor, match, count))
        return 0, [key for key in self.records if fnmatch(key, match)]

    def get(self, key: str) -> str | None:
        self.get_requests.append(key)
        return self.records.get(key)

    def close(self) -> None:
        self.close_calls += 1


@dataclass
class _TemporarySnapshotStore:
    """Read-only degradation snapshot source for the actual health reader."""

    result: SnapshotReadResult
    read_identities: list[ServiceRuntimeIdentity] = field(default_factory=list)
    close_calls: int = 0

    async def read_snapshot(self, identity: ServiceRuntimeIdentity) -> SnapshotReadResult:
        self.read_identities.append(identity)
        return self.result

    async def close(self) -> None:
        self.close_calls += 1


def _closed_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _grpc_health_peer(
    health_service: str,
    state: _PeerState = "serving",
    *,
    servicers: list[health.HealthServicer] | None = None,
) -> Generator[int, None, None]:
    """Official gRPC health peer on loopback; ``down`` yields a port nothing listens on.

    A started peer's servicer is appended to ``servicers`` so a test can change its status.
    """
    if state == "down":
        yield _closed_port()
        return
    server = grpc.server(ThreadPoolExecutor(max_workers=1))
    servicer = health.HealthServicer()
    if servicers is not None:
        servicers.append(servicer)
    registrar_candidate = object_attr(health_pb2_grpc, "add_HealthServicer_to_server")
    if not isinstance(registrar_candidate, _HealthRegistrar):
        raise TypeError("official gRPC health registrar has an invalid contract")
    registrar_candidate(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    servicer.set(
        health_service,
        health_pb2.HealthCheckResponse.SERVING if state == "serving" else health_pb2.HealthCheckResponse.NOT_SERVING,
    )
    server.start()
    try:
        yield port
    finally:
        server.stop(grace=0).wait()


@contextmanager
def _forge_http_peer(state: _PeerState) -> Generator[int, None, None]:
    """Forge ``/healthz`` peer on loopback: 200 ``{"status":"ok"}`` when serving, 503 otherwise."""
    if state == "down":
        yield _closed_port()
        return

    class _Healthz(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = b'{"status":"ok"}'
            self.send_response(200 if state == "serving" and self.path == "/healthz" else 503)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            _ = self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Healthz)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
        assert not thread.is_alive(), "Forge health peer did not stop"


def _config(*, degradation: bool) -> SharedConfig:
    payload: dict[str, object] = {
        "local_mode": True,
        "redis": {"enabled": True, "url": "redis://temporary-registry:6379"},
    }
    if degradation:
        payload["service_degradation"] = {"enabled": True, "environment": "local"}
    return SharedConfig.model_validate(payload)


def _worker_record(endpoint: str) -> str:
    return json.dumps(
        {
            "endpoint": endpoint,
            "health_service": _WORKER_HEALTH_SERVICE,
            "instance": "default",
            "runtime_id": str(_RUNTIME_ID),
            "service": "worker",
            "tenants": [],
            "transport": "grpc",
        },
        sort_keys=True,
    )


def _install_registry_reader(
    monkeypatch: pytest.MonkeyPatch,
    registry: _TemporaryRegistryClient,
    *,
    config: SharedConfig,
    snapshot_store: _TemporarySnapshotStore | None = None,
) -> None:
    monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.core.discovery.services.SyncRedisClient", registry)
    if snapshot_store is not None:

        async def _create_store(
            _projection: ResolvedServiceDegradationConfig,
        ) -> _TemporarySnapshotStore:
            return snapshot_store

        monkeypatch.setattr(reader_module, "create_redis_degradation_store", _create_store)


def _assert_registry_read(
    registry: _TemporaryRegistryClient,
    *,
    expected_keys: list[str],
) -> None:
    assert registry.opened_urls == ["redis://temporary-registry:6379"]
    assert registry.scan_requests == [(0, "contextunity:services:*", 128)]
    assert registry.get_requests == expected_keys
    assert registry.close_calls == 1


def test_status_json_reads_registered_worker_and_preserves_health_planes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 7, 20, 16, 0, tzinfo=UTC)
    identity = ServiceRuntimeIdentity(
        environment="local",
        service="worker",
        instance="default",
        runtime_id=_RUNTIME_ID,
        target=ServiceHealthTarget(transport="grpc", health_service=_WORKER_HEALTH_SERVICE),
    )
    signal = ServiceDegradationSignal(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        first_observed_at=now,
        last_observed_at=now,
        count=2,
    )
    snapshot_store = _TemporarySnapshotStore(
        SnapshotReadResult.valid(
            ServiceDegradationSnapshot(
                identity=identity,
                revision=1,
                updated_at=now,
                signals=(signal,),
            )
        )
    )
    with _grpc_health_peer(_WORKER_HEALTH_SERVICE) as port:
        registry = _TemporaryRegistryClient({_WORKER_REGISTRY_KEY: _worker_record(f"127.0.0.1:{port}")})
        records_before = registry.records
        _install_registry_reader(
            monkeypatch,
            registry,
            config=_config(degradation=True),
            snapshot_store=snapshot_store,
        )

        result = CliRunner().invoke(app, ["status", "--json"])

    assert result.exit_code == 0
    assert registry.records is records_before
    _assert_registry_read(registry, expected_keys=[_WORKER_REGISTRY_KEY])
    assert snapshot_store.read_identities == [identity]
    assert snapshot_store.close_calls == 1
    assert json.loads(result.stdout) == [
        {
            "degradation": "active",
            "identity": {
                "environment": "local",
                "instance": "default",
                "runtime_id": str(_RUNTIME_ID),
                "service": "worker",
                "target": {
                    "health_path": None,
                    "health_service": _WORKER_HEALTH_SERVICE,
                    "transport": "grpc",
                },
            },
            "liveness": "serving",
            "signals": [
                {
                    "code": "brain.embedding.vector_backend_unavailable",
                    "component": "brain_embedding",
                    "count": 2,
                    "first_observed_at": "2026-07-20T16:00:00Z",
                    "last_observed_at": "2026-07-20T16:00:00Z",
                    "severity": "critical",
                }
            ],
        }
    ]


def test_status_with_an_empty_registry_is_undetermined_and_exits_nonzero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = _TemporaryRegistryClient({})
    records_before = registry.records
    _install_registry_reader(monkeypatch, registry, config=_config(degradation=False))
    result = CliRunner().invoke(app, ["status", "--json"])

    assert result.exit_code == 1
    assert registry.records is records_before
    _assert_registry_read(registry, expected_keys=[])
    payload = json.loads(result.stdout)
    assert payload == []


@pytest.mark.parametrize("flags", [[], ["--json"]], ids=["human", "json"])
def test_status_never_emits_a_raw_configured_endpoint(monkeypatch: pytest.MonkeyPatch, flags: list[str]) -> None:
    """A rejected endpoint that embeds credentials is reported unavailable with the credentials redacted."""
    config = CliConfig.model_validate(
        {
            "redis": {"enabled": False},
            "brain_url": "operator:s3cr3t-pw@localhost:1?token=t0ken-q",
            "router_url": "localhost:0#frag-s3cr3t",
            "worker_url": "worker-s3cr3t:pw@",
            "forge": {"http_port": _closed_port()},
        }
    )
    monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)

    result = CliRunner().invoke(app, ["status", *flags])

    assert result.exit_code == 1, result.output
    for secret in ("s3cr3t", "t0ken-q"):
        assert secret not in result.output
    assert "***@localhost:1?***" in result.output
    assert result.output.count("unavailable") >= 3


def test_status_without_a_registry_or_local_target_is_undetermined(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-local target has no topology the CLI may probe, so no rows are invented."""
    config = CliConfig.model_validate({"redis": {"enabled": False}, "cli": {"default_target": "stack:prod"}})
    monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)

    as_json = CliRunner().invoke(app, ["status", "--json"])
    human = CliRunner().invoke(app, ["status"])

    assert (as_json.exit_code, json.loads(as_json.stdout)) == (1, [])
    assert human.exit_code == 1
    assert "Service health unavailable" in human.stdout


@pytest.mark.parametrize("flags", [["--watch"], ["--watch", "--json"]], ids=["human", "json"])
@pytest.mark.parametrize(
    ("worker_states", "expected_exit"),
    [
        pytest.param(("serving", "serving"), 0, id="serving-until-interrupt"),
        pytest.param(("serving", "not_serving"), 1, id="last-reading-not-serving"),
        pytest.param(("not_serving", "serving"), 0, id="last-reading-recovered"),
    ],
)
def test_status_watch_exits_with_its_last_reading_when_interrupted(
    monkeypatch: pytest.MonkeyPatch,
    flags: list[str],
    worker_states: tuple[str, str],
    expected_exit: int,
) -> None:
    """Ctrl+C after two real readings: the second reading decides the exit code."""
    import asyncio

    real_sleep = asyncio.sleep
    with ExitStack() as peers:
        servicers: list[health.HealthServicer] = []
        ports = {
            service: peers.enter_context(_grpc_health_peer(GRPC_HEALTH_SERVICE_NAMES[service], servicers=servicers))
            for service in ("brain", "router", "worker")
        }
        ports["forge"] = peers.enter_context(_forge_http_peer("serving"))
        worker = servicers[2]
        statuses = {
            "serving": health_pb2.HealthCheckResponse.SERVING,
            "not_serving": health_pb2.HealthCheckResponse.NOT_SERVING,
        }
        worker.set(_WORKER_HEALTH_SERVICE, statuses[worker_states[0]])
        config = CliConfig.model_validate(
            {
                "redis": {"enabled": False},
                "brain_url": f"127.0.0.1:{ports['brain']}",
                "router_url": f"127.0.0.1:{ports['router']}",
                "worker_url": f"127.0.0.1:{ports['worker']}",
                "forge": {"http_port": ports["forge"]},
            }
        )
        monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)
        watch_sleeps: list[float] = []

        async def operator_sleep(delay: float) -> None:
            """Stand in for the operator: flip the worker after reading one, press Ctrl+C after reading two."""
            if delay != 2:
                await real_sleep(delay)
                return
            watch_sleeps.append(delay)
            if len(watch_sleeps) == 2:
                raise KeyboardInterrupt
            worker.set(_WORKER_HEALTH_SERVICE, statuses[worker_states[1]])

        monkeypatch.setattr(asyncio, "sleep", operator_sleep)

        result = CliRunner().invoke(app, ["status", *flags])

    assert watch_sleeps == [2, 2]
    assert result.exit_code == expected_exit, result.output
    assert [
        f"liveness={state}" in reading for reading, state in zip(_worker_readings(result.stdout), worker_states)
    ] == [
        True,
        True,
    ]


def _worker_readings(stdout: str) -> list[str]:
    """Return the worker fragment of each emitted reading, human or JSON."""
    if stdout.lstrip().startswith("["):
        return [
            f"liveness={row['liveness']}"
            for line in stdout.splitlines()
            for row in json.loads(line)
            if row["service"] == "worker"
        ]
    return [line for line in stdout.splitlines() if line.startswith("- worker ")]


@pytest.mark.parametrize("flags", [["--watch"], ["--watch", "--json"]], ids=["human", "json"])
def test_status_watch_interrupted_on_an_undetermined_reading_exits_nonzero(
    monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    import asyncio

    config = CliConfig.model_validate({"redis": {"enabled": False}, "cli": {"default_target": "stack:prod"}})
    monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)

    async def interrupt(_delay: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(asyncio, "sleep", interrupt)

    result = CliRunner().invoke(app, ["status", *flags])

    assert result.exit_code == 1, result.output


@pytest.mark.parametrize(
    ("states", "expected_exit"),
    [
        pytest.param({}, 0, id="all-serving"),
        pytest.param({"worker": "not_serving"}, 1, id="worker-not-serving"),
        pytest.param({"router": "down"}, 1, id="router-unreachable"),
        pytest.param({"forge": "not_serving"}, 1, id="forge-not-serving"),
    ],
)
def test_status_probes_the_local_stack_directly_when_no_registry_is_configured(
    monkeypatch: pytest.MonkeyPatch,
    states: dict[str, _PeerState],
    expected_exit: int,
) -> None:
    """Default local config (Redis off) reports each configured endpoint's real liveness."""
    liveness = {"serving": "serving", "not_serving": "not_serving", "down": "unreachable"}
    expected = {service: liveness[states.get(service, "serving")] for service in ("brain", "router", "worker", "forge")}
    with ExitStack() as peers:
        ports = {
            service: peers.enter_context(
                _grpc_health_peer(GRPC_HEALTH_SERVICE_NAMES[service], states.get(service, "serving"))
            )
            for service in ("brain", "router", "worker")
        }
        ports["forge"] = peers.enter_context(_forge_http_peer(states.get("forge", "serving")))
        # ``localhost`` may resolve to ::1 first while local servers bind 127.0.0.1 only.
        endpoints = {
            "brain": f"localhost:{ports['brain']}",
            "router": f"127.0.0.1:{ports['router']}",
            "worker": f"127.0.0.1:{ports['worker']}",
            "forge": f"127.0.0.1:{ports['forge']}",
        }
        config = CliConfig.model_validate(
            {
                "redis": {"enabled": False},
                "brain_url": endpoints["brain"],
                "router_url": endpoints["router"],
                "worker_url": endpoints["worker"],
                "forge": {"http_port": ports["forge"]},
            }
        )
        monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)

        as_json = CliRunner().invoke(app, ["status", "--json"])
        human = CliRunner().invoke(app, ["status"])

    assert as_json.exit_code == expected_exit, as_json.output
    assert json.loads(as_json.stdout) == [
        {
            "degradation": "unknown",
            "endpoint": endpoints[service],
            "liveness": expected[service],
            "service": service,
            "source": "local_direct_probe",
        }
        for service in ("brain", "router", "worker", "forge")
    ]
    assert human.exit_code == expected_exit, human.output
    for service in ("brain", "router", "worker", "forge"):
        assert f"- {service} {endpoints[service]}: liveness={expected[service]} degradation=unknown" in human.stdout


def test_status_propagates_reader_failure_after_closing_reader_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_error = RuntimeError("health reader unavailable")
    closed: list[reader_module.ServiceHealthReader] = []

    async def _read(_self: reader_module.ServiceHealthReader) -> tuple[ServiceHealthView, ...]:
        raise expected_error

    async def _aclose(reader: reader_module.ServiceHealthReader) -> None:
        closed.append(reader)

    monkeypatch.setattr(cli_config, "get_cli_config", lambda: _config(degradation=False))
    monkeypatch.setattr(reader_module.ServiceHealthReader, "read", _read)
    monkeypatch.setattr(reader_module.ServiceHealthReader, "aclose", _aclose)

    with pytest.raises(RuntimeError, match="health reader unavailable") as raised:
        CliRunner().invoke(app, ["status"], catch_exceptions=False)

    assert raised.value is expected_error
    assert len(closed) == 1

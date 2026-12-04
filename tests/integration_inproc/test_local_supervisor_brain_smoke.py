"""Real ``create_local_brain()`` smoke test — the exact factory
``contextunity local up`` (``packages/cli/src/contextunity/cli/local/
supervisor.py::start_grpc_servers``) calls, not a hand-rolled equivalent.

The existing `services/brain/tests/test_local_factory.py` only proves the
wiring (every dependency mocked: fake interceptor, fake gRPC server, fake
storage) — it never starts a real server or does a real Blackboard
write/read. This proves the actual factory boots a working Brain: real
``SqliteBrainStore``, real ``BrainPermissionInterceptor``, real
``DuckDBStore``, real embedder, real gRPC.

Sandboxes ``HOME`` and pins ``CU_BRAIN_SQLITE_PATH`` to a tmp dir first — the
default ``SqliteBrainStore`` path is ``<config dir>/db/brain.sqlite3`` (local
mode means "persist on the developer's machine" by design), which would
otherwise touch the real host filesystem from a test run.

Relies entirely on this directory's autouse ``inproc_auth_env`` fixture
(``conftest.py``) for signing backend / project identity setup and teardown
— it already configures exactly what's needed (``CU_PLATFORM_SECRET``, an
HmacBackend, project identity). Duplicating that setup/teardown manually
inside a single test risks racing the fixture's own lifecycle; every other
test in this directory relies solely on the fixture, and this one does too.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import socket
import sqlite3
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import grpc
import pytest
from contextunity.core import TokenBuilder
from contextunity.core.sdk.payload import get_dict_list, get_json_dict, get_required_str
from grpc_health.v1 import health_pb2

if TYPE_CHECKING:
    from contextunity.cli.local.activation import LocalServiceName

pytestmark = pytest.mark.inproc


def _ephemeral_port() -> int:
    """Bind an ephemeral loopback port so smoke coexists with Compose Brain :50051."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _isolate_local_brain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    prune_interval_seconds: float | None = None,
) -> Generator[tuple[Path, int], None, None]:
    """Reset Brain config, sandbox SQLite onto tmp_path, and bind an ephemeral port."""
    from contextunity.brain.core.config import get_core_config as get_brain_config
    from contextunity.brain.core.config import reset_core_config
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig

    reset_core_config()
    monkeypatch.setenv("HOME", str(tmp_path))
    db_path = tmp_path / ".contextunity" / "brain_local.sqlite3"
    monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(db_path))
    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config, "local_mode", True)
    monkeypatch.setattr(brain_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(
        brain_config,
        "security",
        SharedSecurityConfig(platform_secret="test-secret-1234"),
    )
    monkeypatch.setattr(brain_config, "shield_url", "")
    if prune_interval_seconds is not None:
        monkeypatch.setattr(brain_config, "blackboard_prune_interval_seconds", prune_interval_seconds)
    port = _ephemeral_port()
    monkeypatch.setattr(brain_config, "port", port)
    try:
        yield db_path, port
    finally:
        reset_core_config()


_WATCHED_STOP_GRACE_SECONDS = 2.0
_HealthWatch = grpc.aio.UnaryStreamCall[health_pb2.HealthCheckRequest, health_pb2.HealthCheckResponse]


@asynccontextmanager
async def _watch_health(port: int, service: str) -> AsyncGenerator[_HealthWatch]:
    """Open the official health ``Watch`` stream for one local service; cancel it on exit."""
    from contextunity.core.service_health import GRPC_HEALTH_SERVICE_NAMES

    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    watch = channel.unary_stream(
        "/grpc.health.v1.Health/Watch",
        request_serializer=health_pb2.HealthCheckRequest.SerializeToString,
        response_deserializer=health_pb2.HealthCheckResponse.FromString,
    )
    call = watch(
        health_pb2.HealthCheckRequest(service=GRPC_HEALTH_SERVICE_NAMES[service]),
        timeout=10,
    )
    try:
        yield call
    finally:
        _ = call.cancel()
        await channel.close()


async def _next_status(watch: _HealthWatch) -> object:
    message = await watch.read()
    if not isinstance(message, health_pb2.HealthCheckResponse):
        pytest.fail("health Watch stream ended before the expected status")
    return message.status


def _blackboard_row_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as db:
        row = db.execute("SELECT COUNT(*) FROM blackboard").fetchone()
    if row is None:
        pytest.fail("blackboard COUNT query returned no row")
    count = row[0]
    if not isinstance(count, int):
        pytest.fail("blackboard COUNT was not an int")
    return count


@pytest.mark.asyncio
async def test_create_local_brain_serves_real_blackboard_write_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.local import create_local_brain
    from contextunity.cli.local.service_process import LocalGrpcRuntime
    from contextunity.core.config import SharedConfig
    from contextunity.core.sdk import BrainClient
    from contextunity.core.service_health import GRPC_HEALTH_SERVICE_NAMES, ServiceHealthTarget
    from contextunity.core.service_health.reader import ServiceHealthReader

    with _isolate_local_brain(tmp_path, monkeypatch) as (db_path, port):
        runtime = LocalGrpcRuntime("brain", await create_local_brain())
        await runtime.start()
        try:
            # The CLI local runtime exposes the official health service `contextunity status` probes.
            liveness = await ServiceHealthReader(SharedConfig()).probe_endpoint(
                f"127.0.0.1:{port}",
                ServiceHealthTarget(transport="grpc", health_service=GRPC_HEALTH_SERVICE_NAMES["brain"]),
            )
            assert liveness == "serving"

            token = TokenBuilder().mint_root(
                user_ctx={},
                permissions=("memory:read", "memory:write"),
                allowed_tenants=("local-smoke",),
                ttl_s=3600.0,
            )
            client = BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="local-smoke")
            written = await client.write_blackboard(
                tenant_id="local-smoke",
                scope_path="local.smoke.step1",
                content={"hello": "local mode"},
            )
            record_id = get_required_str(written, "id", label="written.id")
            read = await client.read_blackboard(ids=[record_id], tenant_id="local-smoke")
            records = get_dict_list(read, "records")
            assert len(records) == 1
            assert get_json_dict(records[0], "content") == {"hello": "local mode"}
            await client.channel.close()

            # The on-disk file this test is sandboxing against actually got used —
            # proves HOME redirection worked, not that the write silently no-op'd.
            assert db_path.exists()

            # A watcher that is still connected during the graceful stop is told NOT_SERVING.
            async with _watch_health(port, "brain") as watch:
                assert await _next_status(watch) == health_pb2.HealthCheckResponse.SERVING
                stopping = asyncio.create_task(runtime.stop(_WATCHED_STOP_GRACE_SECONDS))
                assert await _next_status(watch) == health_pb2.HealthCheckResponse.NOT_SERVING
            await stopping
        finally:
            await runtime.stop(0)


@pytest.mark.asyncio
async def test_local_service_process_stops_gracefully_on_sigterm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The subprocess entry (`_run`) owns the SIGTERM the supervisor sends and stops through its runtime."""
    from contextunity.cli.local import service_process
    from contextunity.core.config import SharedConfig
    from contextunity.core.service_health import GRPC_HEALTH_SERVICE_NAMES, ServiceHealthTarget
    from contextunity.core.service_health.reader import ServiceHealthReader

    loop = asyncio.get_running_loop()
    unowned_sigterm = asyncio.Event()
    # Replaced by `_run`'s own handler; it only fires if `_run` stops owning SIGTERM.
    loop.add_signal_handler(signal.SIGTERM, unowned_sigterm.set)
    reader = ServiceHealthReader(SharedConfig())
    target = ServiceHealthTarget(transport="grpc", health_service=GRPC_HEALTH_SERVICE_NAMES["brain"])
    with _isolate_local_brain(tmp_path, monkeypatch) as (_db_path, port):
        serving = asyncio.create_task(service_process._run("brain"))  # pyright: ignore[reportPrivateUsage]
        try:
            deadline = loop.time() + 10
            while await reader.probe_endpoint(f"127.0.0.1:{port}", target) != "serving":
                assert not serving.done(), "local brain process entry exited before serving"
                assert loop.time() < deadline, "local brain process entry did not start serving"
                await asyncio.sleep(0.05)

            os.kill(os.getpid(), signal.SIGTERM)
            await asyncio.wait_for(serving, timeout=10)

            assert not unowned_sigterm.is_set()
            assert await reader.probe_endpoint(f"127.0.0.1:{port}", target) == "unreachable"
        finally:
            if not serving.done():
                _ = serving.cancel()
                _ = await asyncio.gather(serving, return_exceptions=True)
            # `_run` removed its handlers on the way out, so none is left behind on the test loop.
            assert loop.remove_signal_handler(signal.SIGTERM) is unowned_sigterm.is_set()


@pytest.mark.asyncio
async def test_local_brain_prunes_expired_blackboard_records_in_process(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.local import create_local_brain
    from contextunity.core.sdk import BrainClient

    with _isolate_local_brain(tmp_path, monkeypatch, prune_interval_seconds=0.05) as (db_path, port):
        server = await create_local_brain()
        await server.start()
        try:
            token = TokenBuilder().mint_root(
                user_ctx={},
                permissions=("memory:read", "memory:write"),
                allowed_tenants=("local-prune",),
                ttl_s=3600.0,
            )
            client = BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="local-prune")
            await client.write_blackboard(
                tenant_id="local-prune",
                scope_path="local.prune.step1",
                content={"expires": True},
                ttl_seconds=1,
            )
            await client.channel.close()

            assert _blackboard_row_count(db_path) == 1

            count = 1
            deadline = asyncio.get_running_loop().time() + 2.5
            while asyncio.get_running_loop().time() < deadline:
                count = _blackboard_row_count(db_path)
                if count == 0:
                    break
                await asyncio.sleep(0.05)
            assert count == 0
        finally:
            await server.stop(grace=2)


class _NotGrpcServer:
    def __init__(self) -> None:
        self.started = False

    async def start(self) -> None:
        self.started = True

    async def stop(self, grace: float | None) -> None:
        del grace


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("service", "make_server", "error"),
    [
        pytest.param("router", _NotGrpcServer, TypeError, id="factory-result-is-not-a-grpc-server"),
        pytest.param("forge", grpc.aio.server, ValueError, id="service-without-grpc-health-target"),
    ],
)
async def test_local_runtime_rejects_a_server_it_cannot_expose_health_for_before_starting_it(
    service: LocalServiceName,
    make_server: Callable[[], _NotGrpcServer | grpc.aio.Server],
    error: type[Exception],
) -> None:
    from contextunity.cli.local.service_process import LocalGrpcRuntime

    server = make_server()

    with pytest.raises(error):
        _ = LocalGrpcRuntime(service, server)

    if isinstance(server, _NotGrpcServer):
        assert not server.started

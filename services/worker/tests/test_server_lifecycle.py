"""Worker server lifecycle composition tests."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable, Callable, Iterator

import pytest
from contextunity.core import grpc_utils
from contextunity.core.exceptions import ConfigurationError
from contextunity.worker import server
from contextunity.worker.config import WorkerConfig, reset_config, set_config
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.core.registry import WorkerRegistry

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def reset_worker_config_fixture() -> Iterator[None]:
    reset_config()
    yield
    reset_config()


class _HealthLifecycle:
    def __init__(self) -> None:
        self.not_serving = asyncio.Event()

    async def set_not_serving(self) -> None:
        self.not_serving.set()


class _RuntimeHandle:
    def __init__(self) -> None:
        self.health = _HealthLifecycle()


class _GrpcLifecycleBoundary:
    """External gRPC lifecycle boundary with observable shutdown completion."""

    def __init__(
        self,
        *,
        config: WorkerConfig,
        poller_started: asyncio.Event | None = None,
        poller_cancelled: asyncio.Event | None = None,
    ) -> None:
        self.config = config
        self.poller_started = poller_started
        self.poller_cancelled = poller_cancelled
        self.started = asyncio.Event()
        self.stopped = asyncio.Event()
        self.runtime_handle = _RuntimeHandle()

    async def start_grpc_server(
        self,
        _server: object,
        service_name: str,
        port: int | str,
        *,
        host: str = "",
        redis_url: str | None = None,
        config: WorkerConfig | None = None,
    ) -> _RuntimeHandle:
        assert service_name == "worker"
        assert port == self.config.port
        assert host == self.config.host
        assert redis_url == self.config.redis.url
        assert config is not None
        assert config.worker_engine == self.config.worker_engine
        self.started.set()
        return self.runtime_handle

    async def graceful_shutdown(
        self,
        _server: object,
        service_name: str,
        *,
        runtime_handle: object,
        before_stop: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        assert service_name == "Worker"
        assert runtime_handle is self.runtime_handle
        assert before_stop is not None
        if self.poller_started is not None:
            await self.poller_started.wait()
        await before_stop()
        if self.poller_cancelled is not None:
            assert self.poller_cancelled.is_set()
        self.stopped.set()


def _install_worker_config(*, worker_engine: str) -> WorkerConfig:
    config = WorkerConfig(
        worker_engine=worker_engine,
        brain_url="127.0.0.1:50051",
    )
    set_config(config)
    return config


def _install_grpc_boundaries(
    monkeypatch: pytest.MonkeyPatch,
    *,
    config: WorkerConfig,
    poller_started: asyncio.Event | None = None,
    poller_cancelled: asyncio.Event | None = None,
) -> _GrpcLifecycleBoundary:
    lifecycle = _GrpcLifecycleBoundary(
        config=config,
        poller_started=poller_started,
        poller_cancelled=poller_cancelled,
    )
    monkeypatch.setattr(grpc_utils, "start_grpc_server", lifecycle.start_grpc_server)
    monkeypatch.setattr(grpc_utils, "graceful_shutdown", lifecycle.graceful_shutdown)
    return lifecycle


@pytest.mark.asyncio
async def test_serve_non_temporal_starts_grpc_without_temporal_pollers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The non-Temporal engine starts the Worker runtime without pollers."""
    from contextunity.worker.core import worker as worker_runtime

    config = _install_worker_config(worker_engine="huey")
    temporal_started = asyncio.Event()

    async def _temporal_poller() -> None:
        temporal_started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(worker_runtime, "run_workers", _temporal_poller)
    lifecycle = _install_grpc_boundaries(monkeypatch, config=config)

    await server.serve()

    assert lifecycle.started.is_set()
    assert lifecycle.stopped.is_set()
    assert not temporal_started.is_set()


@pytest.mark.asyncio
async def test_serve_cancels_temporal_pollers_before_graceful_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Temporal pollers are actively cancelled before the gRPC stop completes."""
    from contextunity.worker.core import worker as worker_runtime

    config = _install_worker_config(worker_engine="temporal")
    poller_started = asyncio.Event()
    poller_cancelled = asyncio.Event()

    async def _temporal_poller() -> None:
        poller_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            poller_cancelled.set()
            raise

    monkeypatch.setattr(worker_runtime, "run_workers", _temporal_poller)
    lifecycle = _install_grpc_boundaries(
        monkeypatch,
        config=config,
        poller_started=poller_started,
        poller_cancelled=poller_cancelled,
    )

    await server.serve()

    assert poller_cancelled.is_set()
    assert lifecycle.stopped.is_set()
    assert not lifecycle.runtime_handle.health.not_serving.is_set()


async def _poller_raises() -> None:
    raise RuntimeError("temporal connection lost")


async def _poller_returns() -> None:
    return None


async def _poller_cancelled_externally() -> None:
    _ = next(t for t in asyncio.all_tasks() if t.get_name() == "worker-temporal-pollers").cancel()
    await asyncio.Event().wait()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("poller", "expected_log"),
    [
        (_poller_raises, "exited with RuntimeError: temporal connection lost"),
        (_poller_returns, "task ended unexpectedly without error"),
        (_poller_cancelled_externally, "exited with CancelledError"),
        (None, "exited with ModuleNotFoundError: import of contextunity.worker.core.worker"),
    ],
    ids=["raises", "returns", "external-cancel", "import-failure"],
)
async def test_poller_exit_reports_not_serving_without_stopping_grpc(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    poller: Callable[[], Awaitable[None]] | None,
    expected_log: str,
) -> None:
    """Any non-shutdown poller exit flips health and logs; gRPC serves until graceful stop."""
    from contextunity.worker.core import worker as worker_runtime

    if poller is None:
        monkeypatch.setitem(sys.modules, worker_runtime.__name__, None)
    else:
        monkeypatch.setattr(worker_runtime, "run_workers", poller)
    lifecycle = _install_grpc_boundaries(monkeypatch, config=_install_worker_config(worker_engine="temporal"))
    health = lifecycle.runtime_handle.health
    lifecycle.poller_started = health.not_serving  # graceful stop begins only after the flip

    await server.serve()

    assert health.not_serving.is_set()
    assert lifecycle.stopped.is_set()
    assert f"[ERROR] {server.__name__}: Temporal pollers {expected_log}" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_serve_degrades_when_cancelled_temporal_poller_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A poller cleanup error does not prevent the delegated graceful stop."""
    from contextunity.worker.core import worker as worker_runtime

    config = _install_worker_config(worker_engine="temporal")
    poller_started = asyncio.Event()
    poller_cancelled = asyncio.Event()

    async def _failing_temporal_poller() -> None:
        poller_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            poller_cancelled.set()
            raise RuntimeError("poller cleanup failed")

    monkeypatch.setattr(worker_runtime, "run_workers", _failing_temporal_poller)
    lifecycle = _install_grpc_boundaries(
        monkeypatch,
        config=config,
        poller_started=poller_started,
        poller_cancelled=poller_cancelled,
    )

    await server.serve()

    assert poller_cancelled.is_set()
    assert lifecycle.stopped.is_set()
    assert not lifecycle.runtime_handle.health.not_serving.is_set()


@pytest.mark.asyncio
async def test_run_workers_rejects_unknown_requested_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A requested module name must not degrade into a successful no-op."""
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    monkeypatch.setattr(worker_runtime, "get_registry", lambda: registry)

    with pytest.raises(WorkerValidationError, match="Unknown worker module"):
        await worker_runtime.run_workers(modules=["missing-module"])


@pytest.mark.asyncio
async def test_run_workers_rejects_when_no_enabled_queue_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Temporal process with no enabled queue must fail startup visibly."""
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    registry.discover_plugins()
    for module in registry.get_all_modules():
        registry.disable_module(module.name)
    monkeypatch.setattr(worker_runtime, "get_registry", lambda: registry)

    with pytest.raises(ConfigurationError, match="No enabled worker queues"):
        await worker_runtime.run_workers()

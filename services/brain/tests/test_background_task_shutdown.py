"""Bounded shutdown ownership tests for Brain service entry points."""

from __future__ import annotations

import asyncio

import pytest

from contextunity.brain.graph_enrichment.runner import GraphEnrichmentRunner
from contextunity.brain.service import _shutdown
from contextunity.brain.service._shutdown import TaskShutdownTimeout, stop_owned_task
from contextunity.brain.service.local import LocalBrainServer


class _NoopStorage:
    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int:
        _ = tenant_id
        return 0


class _RecordingGrpcServer:
    def __init__(self) -> None:
        self.stop_calls = 0

    async def start(self) -> None:
        return None

    async def stop(self, grace: float | None) -> None:
        _ = grace
        self.stop_calls += 1

    async def wait_for_termination(self, timeout: float | None = None) -> bool:
        _ = timeout
        return True


class _CancellationResistantRunner(GraphEnrichmentRunner):
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def serve(self, stop: asyncio.Event, *, interval_seconds: float = 1.0) -> None:
        _ = stop, interval_seconds
        self.started.set()
        while not self.release.is_set():
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                continue


def _shorten_shutdown_deadlines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_shutdown, "_COOPERATIVE_STOP_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(_shutdown, "_CANCELLATION_STOP_TIMEOUT_SECONDS", 0.01)


@pytest.mark.asyncio
async def test_shared_server_local_shutdown_reports_typed_timeout_after_both_deadlines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _shorten_shutdown_deadlines(monkeypatch)
    runner = _CancellationResistantRunner()
    stop = asyncio.Event()
    task = asyncio.create_task(runner.serve(stop))
    await runner.started.wait()

    failure = await stop_owned_task(task, stop=stop)

    assert isinstance(failure, TaskShutdownTimeout)
    assert stop.is_set()
    assert not task.done()

    runner.release.set()
    task.cancel()
    await asyncio.wait_for(task, timeout=1)


@pytest.mark.asyncio
async def test_local_stop_keeps_drain_blocked_until_resistant_task_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _shorten_shutdown_deadlines(monkeypatch)
    grpc_server = _RecordingGrpcServer()
    runner = _CancellationResistantRunner()
    local_server = LocalBrainServer(
        grpc_server=grpc_server,
        storage=_NoopStorage(),
        graph_enrichment_runner=runner,
        prune_interval_seconds=0,
    )
    await local_server.start()
    await runner.started.wait()

    with pytest.raises(TaskShutdownTimeout):
        await local_server.stop()
    assert getattr(local_server, "_lifecycle_state") == "stopping"
    assert grpc_server.stop_calls == 0

    with pytest.raises(TaskShutdownTimeout):
        await local_server.stop()
    assert getattr(local_server, "_lifecycle_state") == "stopping"
    assert grpc_server.stop_calls == 0

    runner.release.set()
    await asyncio.wait_for(local_server.stop(), timeout=1)

    assert grpc_server.stop_calls == 1
    assert getattr(local_server, "_lifecycle_state") == "stopped"

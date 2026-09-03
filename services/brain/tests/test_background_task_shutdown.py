"""Bounded shutdown ownership tests for Brain service entry points."""

from __future__ import annotations

import asyncio

import pytest

from contextunity.brain.graph_enrichment.runner import GraphEnrichmentRunner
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
                await self.release.wait()
            except asyncio.CancelledError:
                continue


@pytest.mark.asyncio
async def test_local_stop_keeps_drain_blocked_until_resistant_task_exits() -> None:
    grpc_server = _RecordingGrpcServer()
    runner = _CancellationResistantRunner()
    local_server = LocalBrainServer(
        grpc_server=grpc_server,
        storage=_NoopStorage(),
        graph_enrichment_runner=runner,
        prune_interval_seconds=0,
    )
    await local_server.start()
    try:
        await runner.started.wait()

        with pytest.raises(Exception, match="owned task ignored cooperative and cancellation"):
            await asyncio.wait_for(local_server.stop(), timeout=5)
        assert grpc_server.stop_calls == 0
        assert any(
            task.get_name() == "local-brain-document-graph-runner" and not task.done()
            for task in asyncio.all_tasks()
        )
    finally:
        runner.release.set()
        await asyncio.wait_for(local_server.stop(), timeout=1)

    assert grpc_server.stop_calls == 1

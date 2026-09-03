"""Tests for local Brain service factory wiring."""

from __future__ import annotations

import asyncio

import pytest

import contextunity.brain.service.local as local_module
from contextunity.brain.core.config import (
    BrainConfig,
    GraphEnrichmentConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.graph_enrichment.runner import GraphEnrichmentRunner
from contextunity.brain.service.local import LocalBrainServer, validate_local_vector_support


def test_enabled_local_enrichment_degrades_without_vector_runtime() -> None:
    """Local mode remains available without its optional vector backend."""
    assert not validate_local_vector_support(
        enrichment_enabled=True,
        provider="onnx",
        has_sqlite_vec=False,
    )


def test_disabled_local_enrichment_needs_no_vector_dependencies() -> None:
    """Local non-vector workflows stay lightweight while the gate is off."""
    assert not validate_local_vector_support(
        enrichment_enabled=False,
        provider="onnx",
        has_sqlite_vec=False,
    )


class _FailingStopGrpcServer:
    def __init__(self) -> None:
        self.stop_calls = 0

    async def start(self) -> None:
        return None

    async def stop(self, grace: float | None) -> None:
        _ = grace
        self.stop_calls += 1
        if self.stop_calls == 1:
            raise RuntimeError("grpc stop failed")

    async def wait_for_termination(self, timeout: float | None = None) -> bool:
        _ = timeout
        return True


class _NoopStorage:
    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int:
        _ = tenant_id
        return 0


class _RecordingGrpcServer:
    def __init__(self) -> None:
        self.stop_calls = 0

    async def start(self) -> None:
        return None

    def add_insecure_port(self, address: str) -> int:
        del address
        return 1

    async def stop(self, grace: float | None) -> None:
        _ = grace
        self.stop_calls += 1

    async def wait_for_termination(self, timeout: float | None = None) -> bool:
        _ = timeout
        return True


class _FactoryStorage(_NoopStorage):
    def has_sqlite_vec(self) -> bool:
        return False


class _FactoryBrain:
    cell_edge_use_case = object()


class _DisabledRunnerMustNotStart:
    def __init__(self, **kwargs: object) -> None:
        del kwargs
        raise AssertionError("default-disabled graph enrichment must not create a runner")


def _create_factory_storage(**kwargs: object) -> _FactoryStorage:
    del kwargs
    return _FactoryStorage()


def _create_factory_brain(**kwargs: object) -> _FactoryBrain:
    del kwargs
    return _FactoryBrain()


def _create_factory_embedder(config: BrainConfig) -> object:
    del config
    return object()


def _create_recording_grpc_server(**kwargs: object) -> _RecordingGrpcServer:
    del kwargs
    return _RecordingGrpcServer()


def _register_fake_brain_servicer(servicer: object, server: object) -> None:
    del servicer, server


@pytest.mark.asyncio
async def test_create_local_brain_default_graph_gate_does_not_start_or_claim_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default C0 composition starts no graph runner and therefore claims no jobs."""
    grpc_server = _RecordingGrpcServer()
    set_core_config(BrainConfig(port=0, graph_enrichment=GraphEnrichmentConfig()))
    monkeypatch.setattr(local_module, "SqliteBrainStore", _create_factory_storage)
    monkeypatch.setattr(local_module, "DuckDBStore", object)
    monkeypatch.setattr(local_module, "BrainService", _create_factory_brain)
    monkeypatch.setattr(local_module, "get_embedder", _create_factory_embedder)
    monkeypatch.setattr(local_module.grpc.aio, "server", _create_recording_grpc_server)
    monkeypatch.setattr(
        local_module.brain_pb2_grpc,
        "add_BrainServiceServicer_to_server",
        _register_fake_brain_servicer,
    )
    monkeypatch.setattr(local_module, "GraphEnrichmentRunner", _DisabledRunnerMustNotStart)
    try:
        server = await local_module.create_local_brain()
    finally:
        reset_core_config()

    assert isinstance(server, LocalBrainServer)
    assert grpc_server.stop_calls == 0


@pytest.mark.asyncio
async def test_local_stop_retains_cleanup_ownership_after_grpc_failure() -> None:
    grpc_server = _FailingStopGrpcServer()
    server = LocalBrainServer(
        grpc_server=grpc_server,
        storage=_NoopStorage(),
        graph_enrichment_runner=None,
        prune_interval_seconds=0,
    )
    await server.start()

    with pytest.raises(RuntimeError, match="grpc stop failed"):
        await server.stop()

    await server.stop()
    assert grpc_server.stop_calls == 2


@pytest.mark.asyncio
async def test_local_wait_termination_stops_prune_only_server() -> None:
    grpc_server = _FailingStopGrpcServer()
    grpc_server.stop_calls = 1
    server = LocalBrainServer(
        grpc_server=grpc_server,
        storage=_NoopStorage(),
        graph_enrichment_runner=None,
        prune_interval_seconds=60,
    )
    await server.start()

    assert await asyncio.wait_for(server.wait_for_termination(timeout=0.01), timeout=5) is True
    assert grpc_server.stop_calls == 2


@pytest.mark.asyncio
async def test_local_server_starts_and_stops_real_graph_enrichment_runner() -> None:
    """The public local lifecycle owns the configured graph-runner task."""
    from services.brain.tests.graph_enrichment_runner_failure_support import (
        ScriptedGraphRunnerStorage,
        claim,
    )

    storage = ScriptedGraphRunnerStorage(
        claim(),
        expected_claimant_id="brain-local:test",
    )
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=None,
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-local:test",
    )
    grpc_server = _RecordingGrpcServer()
    server = LocalBrainServer(
        grpc_server=grpc_server,
        storage=_NoopStorage(),
        graph_enrichment_runner=runner,
        prune_interval_seconds=0,
    )

    async def wait_for_runner_claim() -> None:
        while not storage.claim_requests:
            await asyncio.sleep(0)

    await server.start()
    await asyncio.wait_for(wait_for_runner_claim(), timeout=1)
    await server.stop()

    assert storage.claim_requests[0].claimant_id == "brain-local:test"
    assert grpc_server.stop_calls == 1

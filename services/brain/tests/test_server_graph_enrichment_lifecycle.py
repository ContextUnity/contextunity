"""Composition tests for the server-owned graph-enrichment lifecycle."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig

import contextunity.brain.service.server as server_module
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    GraphEnrichmentConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.composition import create_brain_server_composition
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _start_grpc_server(*args: object, **kwargs: object) -> object:
    del args, kwargs
    return object()


async def _graceful_shutdown(*args: object, **kwargs: object) -> None:
    del args, kwargs
    await asyncio.sleep(0)


def _configure_server(monkeypatch: pytest.MonkeyPatch, config: BrainConfig, db_path: str) -> None:
    composition = create_brain_server_composition(
        config=config,
        storage=SqliteBrainStore(db_path=db_path, vector_dim=config.postgres.vector_dim),
    )
    monkeypatch.setattr(
        server_module,
        "create_production_brain_server_composition",
        lambda: composition,
    )
    import contextunity.core.grpc_utils as grpc_utils

    monkeypatch.setattr(grpc_utils, "start_grpc_server", _start_grpc_server)
    monkeypatch.setattr(grpc_utils, "graceful_shutdown", _graceful_shutdown)


def _config(graph_enrichment: GraphEnrichmentConfig) -> BrainConfig:
    return BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret="graph-enrichment-lifecycle-secret"),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic", dimension=8, space_id="graph-enrichment-lifecycle-v1"
        ),
        graph_enrichment=graph_enrichment,
    )


class _DisabledRunnerMustNotStart:
    def __init__(self, **kwargs: object) -> None:
        del kwargs
        raise AssertionError("default-disabled graph enrichment must not create a runner")


@pytest.mark.asyncio
async def test_server_default_graph_gate_does_not_start_or_claim_runner(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The default server composition has no runner that could mutate graph jobs."""
    config = _config(GraphEnrichmentConfig())
    set_core_config(config)
    try:
        _configure_server(monkeypatch, config, str(tmp_path / "disabled.sqlite3"))
        monkeypatch.setattr(server_module, "GraphEnrichmentRunner", _DisabledRunnerMustNotStart)
        await server_module.serve()
    finally:
        reset_core_config()


class _RecordingRunner:
    instances: list["_RecordingRunner"] = []

    def __init__(self, **kwargs: object) -> None:
        del kwargs
        self.serve_calls = 0
        self.instances.append(self)

    async def serve(self, stop: asyncio.Event) -> None:
        self.serve_calls += 1
        await stop.wait()


@pytest.mark.asyncio
async def test_server_enabled_graph_gate_starts_and_stops_runner(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An enabled C0 composition owns the runner through server shutdown."""
    _RecordingRunner.instances.clear()
    config = _config(GraphEnrichmentConfig(enabled=True))
    set_core_config(config)
    try:
        _configure_server(monkeypatch, config, str(tmp_path / "enabled.sqlite3"))
        monkeypatch.setattr(server_module, "GraphEnrichmentRunner", _RecordingRunner)
        await server_module.serve()
    finally:
        reset_core_config()

    assert len(_RecordingRunner.instances) == 1
    assert _RecordingRunner.instances[0].serve_calls == 1

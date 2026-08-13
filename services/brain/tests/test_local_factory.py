"""Tests for local Brain service factory wiring."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.brain.service.local import LocalBrainServer, validate_local_vector_support


def test_enabled_local_enrichment_rejects_missing_vector_runtime() -> None:
    """Local mode cannot accept embedding work without a vector backend."""
    with pytest.raises(ConfigurationError, match="--extra local-vectors"):
        validate_local_vector_support(
            enrichment_enabled=True,
            provider="onnx",
            has_sqlite_vec=False,
        )


def test_disabled_local_enrichment_needs_no_vector_dependencies() -> None:
    """Local non-vector workflows stay lightweight while the gate is off."""
    validate_local_vector_support(
        enrichment_enabled=False,
        provider="onnx",
        has_sqlite_vec=False,
    )


@pytest.mark.asyncio
async def test_local_brain_passes_config_to_permission_interceptor(monkeypatch):
    from contextunity.brain.service import interceptors, local

    cfg = SimpleNamespace(
        shield_url="shield.local:50054",
        port=55051,
        sqlite_path="/tmp/test-brain.sqlite3",
        embeddings=SimpleNamespace(dimension=768, provider="onnx"),
        embedding_enrichment=SimpleNamespace(enabled=False),
    )
    seen = {}

    class FakeInterceptor:
        def __init__(self, *, shield_url, config):
            seen["shield_url"] = shield_url
            seen["config"] = config

    class FakeServer:
        def __init__(self, *, interceptors):
            seen["interceptors"] = interceptors

        def add_insecure_port(self, endpoint):
            seen["endpoint"] = endpoint
            return 1

    monkeypatch.setattr("contextunity.brain.core.config.get_core_config", lambda: cfg)
    monkeypatch.setattr(interceptors, "BrainPermissionInterceptor", FakeInterceptor)
    monkeypatch.setattr(
        local.grpc.aio, "server", lambda *, interceptors: FakeServer(interceptors=interceptors)
    )
    monkeypatch.setattr(
        local,
        "SqliteBrainStore",
        lambda *, db_path, vector_dim: SimpleNamespace(has_sqlite_vec=lambda: False),
    )
    monkeypatch.setattr(local, "DuckDBStore", lambda: object())
    monkeypatch.setattr(local, "get_embedder", lambda _cfg: object())
    monkeypatch.setattr(local, "BrainService", lambda **kwargs: object())
    monkeypatch.setattr(
        local.brain_pb2_grpc, "add_BrainServiceServicer_to_server", lambda service, server: None
    )

    server = await local.create_local_brain()

    assert isinstance(server.grpc_server, FakeServer)
    assert seen["shield_url"] == "shield.local:50054"
    assert seen["config"] is cfg
    assert seen["endpoint"] == "127.0.0.1:55051"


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
    assert server._lifecycle_state == "stopping"

    await server.stop()
    assert grpc_server.stop_calls == 2
    assert server._lifecycle_state == "stopped"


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

    assert await server.wait_for_termination() is True
    assert server._prune_task is None
    assert server._lifecycle_state == "stopped"

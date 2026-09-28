"""Public Router/Brain fixtures shared by in-process and live evaluation tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import grpc
import pytest
from contextunity.core import TokenBuilder, contextunit_pb2

if TYPE_CHECKING:
    from contextunity.brain.core.config import BrainConfig
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.storage.sqlite import SqliteBrainStore


class _SqliteBrainServiceFactory(Protocol):
    """Typed construction surface used by the in-process SQLite fixture."""

    def __call__(self, storage: SqliteBrainStore) -> BrainService: ...


class BrainGrpcCommandCounts:
    """Public in-process Brain RPC observations for composed-client tests."""

    def __init__(self) -> None:
        self.query_synapses = 0


@pytest.fixture
def inproc_auth_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Install isolated local auth and reset every mutated process-global singleton."""
    from contextunity.brain.core.config import get_core_config as get_brain_config
    from contextunity.brain.core.config import reset_core_config as reset_brain_config
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
    from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
    from contextunity.router.core.config import get_core_config as get_router_config
    from contextunity.router.core.config import reset_core_config as reset_router_config
    from contextunity.router.cortex.brain_reads.control import reset_brain_read_control_plane

    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "isolated-config"))
    reset_cli_config()
    reset_auth_context()
    reset_brain_read_control_plane()
    reset_core_config()
    reset_brain_config()
    reset_router_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret-1234")
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    monkeypatch.setenv("CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED", "false")

    config = get_core_config()
    monkeypatch.setattr(config, "local_mode", True)
    monkeypatch.setattr(config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config, "shield_url", "")
    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config, "local_mode", True)
    monkeypatch.setattr(brain_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(
        brain_config,
        "security",
        SharedSecurityConfig(platform_secret="test-secret-1234"),
    )
    monkeypatch.setattr(brain_config, "shield_url", "")
    monkeypatch.setattr(brain_config.synapses, "enabled", True)
    monkeypatch.setattr(brain_config.synapses, "outcome_resolver_enabled", True)
    router_config = get_router_config()
    monkeypatch.setattr(router_config, "local_mode", True)
    monkeypatch.setattr(router_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(
        router_config,
        "security",
        SharedSecurityConfig(platform_secret="test-secret-1234"),
    )
    monkeypatch.setattr(router_config, "shield_url", "")

    set_project_identity(project_id="test-project", allowed_tenants=("test-project",))
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))
    try:
        yield
    finally:
        reset_brain_read_control_plane()
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_cli_config()
        reset_core_config()
        reset_brain_config()
        reset_router_config()


@pytest.fixture
def token_builder(inproc_auth_env: None) -> TokenBuilder:
    """Build tokens only after the local signing backend is configured."""
    _ = inproc_auth_env
    return TokenBuilder()


@pytest.fixture
def brain_permission_config(inproc_auth_env: None) -> BrainConfig:
    """Return the real local Brain config configured by ``inproc_auth_env``."""
    _ = inproc_auth_env
    from contextunity.brain.core.config import get_core_config as get_brain_config

    return get_brain_config()


@pytest.fixture
def brain_grpc_command_counts() -> BrainGrpcCommandCounts:
    return BrainGrpcCommandCounts()


@pytest.fixture
async def brain_grpc_addr(
    tmp_path: Path,
    inproc_auth_env: None,
    brain_permission_config: BrainConfig,
    brain_grpc_command_counts: BrainGrpcCommandCounts,
) -> AsyncIterator[str]:
    """Serve Brain with deterministic embeddings and isolated SQLite storage."""
    _ = inproc_auth_env
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    class CountingBrainService(BrainService):
        async def QuerySynapses(
            self,
            request: contextunit_pb2.ContextUnit,
            context: grpc.ServicerContext,
        ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
            brain_grpc_command_counts.query_synapses += 1
            async for response in super().QuerySynapses(request, context):
                yield response

    storage = SqliteBrainStore(db_path=str(tmp_path / "brain-inproc.sqlite3"), vector_dim=8)
    brain_permission_config.embeddings.provider = "deterministic"
    brain_permission_config.embeddings.dimension = 8
    brain_permission_config.cell_edges = brain_permission_config.cell_edges.model_copy(update={"enabled": True})
    brain_service_factory: _SqliteBrainServiceFactory = CountingBrainService
    servicer = brain_service_factory(storage)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=brain_permission_config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)

"""Shared fixtures: HMAC auth + ephemeral in-process gRPC servers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from unittest.mock import AsyncMock, MagicMock, patch

import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.sdk.payload import get_str
from contextunity.core.tokens import ProjectBound
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import DispatcherExecutionPorts
from contextunity.router.service.payloads import GraphEntry

if TYPE_CHECKING:
    from contextunity.brain.core.config import BrainConfig
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.storage.postgres import PostgresBrainStore
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.router.core.config import RouterConfig
    from contextunity.shield.config import ShieldConfig
    from contextunity.worker.config import WorkerConfig
    from contextunity.worker.engines.base import BaseTaskEngine
    from integration_inproc.live_runtime_support import _postgres_brain_store as _migrated_postgres_store
else:

    @asynccontextmanager
    async def _migrated_postgres_store(dsn: str, schema: str) -> AsyncIterator[PostgresBrainStore]:
        """Load the Brain migration fixture only for the optional Postgres lane."""
        from services.brain.tests.postgres_test_store import migrated_postgres_store

        async with migrated_postgres_store(dsn, schema) as storage:
            yield storage


class _SqliteBrainServiceFactory(Protocol):
    """Typed construction surface used by the in-process SQLite fixture."""

    def __call__(self, storage: SqliteBrainStore) -> BrainService: ...


class BrainGrpcCommandCounts:
    """Public in-process Brain RPC observations for composed-client tests."""

    def __init__(self) -> None:
        self.query_synapses = 0


class ShieldSessionSignature:
    """Serialized Shield session bearer returned by the in-process signing backend."""

    def __init__(self, bearer: str) -> None:
        self._bearer = bearer

    def serialize(self) -> str:
        return self._bearer


class ShieldSessionSigningBackend:
    """Local signing backend that presents one real Shield-issued session bearer."""

    def __init__(self, bearer: str) -> None:
        self._bearer = bearer

    def sign(self, payload: bytes) -> ShieldSessionSignature:
        del payload
        return ShieldSessionSignature(self._bearer)


INPROC_ROUTER_PROJECT_ID = "test-project"
INPROC_ROUTER_GRAPH_KEY = "test_graph"


@asynccontextmanager
async def _serve_shield(config: ShieldConfig) -> AsyncGenerator[str]:
    """Serve Shield with its production interceptor on an ephemeral port."""
    from contextunity.core import shield_pb2_grpc
    from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
    from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
    from contextunity.shield.service.shield_service import ShieldService

    servicer = ShieldService(config)
    assert isinstance(servicer.secrets.backend, SqliteSecretStore)
    server = grpc.aio.server(interceptors=[ShieldPermissionInterceptor(shield_url="", config=config)])
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def skip_inproc_graph_compile(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip YAML/builtin compile; RegisterManifest still fills graphs and callbacks."""
    import contextunity.router.service.mixins.registration as registration_module

    def _register_graph_without_compile(
        project_id: str,
        graph_config: GraphEntry,
        *,
        available_tools: set[str] | None = None,
    ) -> str:
        _ = available_tools
        return f"project:{project_id}:{graph_config.name or INPROC_ROUTER_GRAPH_KEY}"

    monkeypatch.setattr(
        registration_module,
        "register_graph_for_project",
        _register_graph_without_compile,
    )


async def register_inproc_router_manifest(
    addr: str,
    token_builder: TokenBuilder,
    *,
    project_id: str = INPROC_ROUTER_PROJECT_ID,
    tenant_id: str = INPROC_ROUTER_PROJECT_ID,
    graph_key: str = INPROC_ROUTER_GRAPH_KEY,
) -> None:
    """Seed graphs through RegisterManifest (not DispatcherService privates)."""
    channel = grpc.aio.insecure_channel(addr)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        unit = ContextUnit(
            payload={
                "bundle": {
                    "project_id": project_id,
                    "allowed_tenants": [tenant_id],
                    "default_graph": graph_key,
                    "graph": {
                        graph_key: {
                            "builtin": "dispatcher",
                            "router_callbacks": ["allowed_node"],
                        }
                    },
                    "policy": {},
                }
            },
            provenance=["inproc:register_manifest"],
        )
        token = token_builder.mint_root(
            user_ctx={},
            permissions=(f"tools:register:{project_id}",),
            project_binding=ProjectBound(project_id),
            allowed_tenants=(tenant_id,),
            user_id="user-123",
            ttl_s=3600.0,
        )
        response_pb = await stub.RegisterManifest(
            unit.to_protobuf(contextunit_pb2),
            metadata=create_grpc_metadata_with_token(
                token,
                backend=get_signing_backend(),
            ),
        )
        payload = ContextUnit.from_protobuf(response_pb).payload
        assert get_str(payload, "status") == "ok"
    finally:
        await channel.close()


@pytest.fixture
def brain_postgres_dsn(brain_test_dsn: str) -> str:
    """Expose the pytest-configured dedicated live Brain test endpoint."""
    return brain_test_dsn


@pytest.fixture(autouse=True)
def inproc_auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """HMAC signing + project identity (matches contract smoke setup).

    ``set_signing_backend``/``set_project_identity`` mutate process-global
    singletons that ``monkeypatch`` does not know how to undo. Without an
    explicit reset on teardown, any other test file that shares a pytest
    session with this directory (e.g. a combined ``pytest packages/ services/
    tests/`` run) can silently inherit this HMAC backend/project identity —
    order-dependent failures elsewhere are a symptom of this leak, not of
    the other tests themselves.
    """
    from contextunity.brain.core.config import get_core_config as get_brain_config
    from contextunity.brain.core.config import reset_core_config as reset_brain_config
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
    from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
    from contextunity.router.core.config import get_core_config as get_router_config
    from contextunity.router.core.config import reset_core_config as reset_router_config
    from contextunity.router.cortex.brain_reads.control import reset_brain_read_control_plane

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

    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret-1234")

    set_project_identity(project_id="test-project", allowed_tenants=("test-project",))
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))
    try:
        yield
    finally:
        reset_brain_read_control_plane()
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()
        reset_brain_config()
        reset_router_config()


@pytest.fixture
def token_builder() -> TokenBuilder:
    return TokenBuilder()


@pytest.fixture
def brain_permission_config() -> BrainConfig:
    """Return the real local Brain config configured by ``inproc_auth_env``."""
    from contextunity.brain.core.config import get_core_config as get_brain_config

    return get_brain_config()


@pytest.fixture
def router_permission_config() -> RouterConfig:
    """Return the real local Router config configured by ``inproc_auth_env``."""
    from contextunity.router.core.config import get_core_config as get_router_config

    return get_router_config()


@pytest.fixture
def worker_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("worker:execute", "worker:read"),
        allowed_tenants=("test-project",),
        ttl_s=3600.0,
    )


@pytest.fixture
def shield_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("shield:check",),
        ttl_s=3600.0,
    )


@pytest.fixture
def router_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("router:execute_node",),
        ttl_s=3600.0,
    )


@pytest.fixture
def deny_token_no_service_perms(token_builder: TokenBuilder) -> ContextToken:
    """Token with no Worker/Router/Shield RPC permissions (negative paths)."""
    return token_builder.mint_root(user_ctx={}, permissions=("brain:read",), ttl_s=3600.0)


@pytest.fixture
def worker_service_config() -> WorkerConfig:
    """Return the default Worker config used by the canonical transport fixture."""
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
    from contextunity.worker.config import WorkerConfig

    return WorkerConfig(
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret="test-secret-1234"),
    )


@pytest.fixture
def worker_engine() -> BaseTaskEngine | None:
    """Allow transport tests to provide a typed engine observation seam."""
    return None


@pytest.fixture
async def worker_grpc_addr(
    monkeypatch: pytest.MonkeyPatch,
    worker_service_config: WorkerConfig,
    worker_engine: BaseTaskEngine | None,
) -> AsyncIterator[str]:
    """WorkerService + WorkerPermissionInterceptor on an ephemeral port."""
    monkeypatch.setenv("WORKER_ENGINE", "temporal")

    with patch("contextunity.worker.service.get_config", return_value=worker_service_config):
        with patch("contextunity.worker.engines.temporal_engine.TemporalEngine") as mock_te:
            engine = MagicMock()
            engine.start_workflow = AsyncMock(
                return_value={
                    "workflow_id": "wf-inproc",
                    "run_id": "run-inproc",
                    "status": "started",
                }
            )
            engine.get_task_status = AsyncMock(return_value={"status": "completed", "result": {}})
            mock_te.return_value = engine

            from contextunity.core import worker_pb2_grpc
            from contextunity.worker.interceptors import WorkerPermissionInterceptor
            from contextunity.worker.service import WorkerService

            if worker_engine is None:
                mock_te.return_value = engine
                servicer = WorkerService()
            else:
                servicer = WorkerService(engine_override=worker_engine)
            server = grpc.aio.server(
                interceptors=[WorkerPermissionInterceptor(shield_url="", config=worker_service_config)]
            )
            worker_pb2_grpc.add_WorkerServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            try:
                yield f"127.0.0.1:{port}"
            finally:
                await server.stop(5.0)


@pytest.fixture
async def shield_grpc_addr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[str]:
    """ShieldService + ShieldPermissionInterceptor backed by encrypted SQLite secrets."""
    db_path = tmp_path / "shield-inproc.db"
    monkeypatch.setenv("SHIELD_DB_PATH", str(db_path))
    monkeypatch.setenv("SHIELD_SECRET_BACKEND", "sqlite")
    monkeypatch.setenv("SHIELD_ENCRYPTION_BACKEND", "fernet")
    monkeypatch.setenv("SHIELD_MASTER_KEY", "rH5KIBASIyJMMOLIqBtUkLXMFsDpsP1I1KbgayDrVMs=")

    from contextunity.core.permissions import Permissions
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.config import reset_config as reset_shield_config
    from contextunity.shield.db import ShieldDB

    reset_shield_config()
    config = load_shield_config()
    monkeypatch.setattr(config, "local_mode", True)
    shield_db = ShieldDB(
        config.shield_db_path,
        master_key=config.shield_master_key,
        dev_mode=config.dev_mode,
    )
    shield_db.create_project(
        "test-project",
        hmac_secret="test-secret-1234",
        permissions=[
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
            Permissions.SHIELD_CHECK,
            Permissions.SHIELD_SECRETS_READ,
            Permissions.SHIELD_SECRETS_WRITE,
            Permissions.SHIELD_TRACE_ARTIFACT_PROTECT,
            Permissions.BRAIN_READ,
        ],
    )
    try:
        async with _serve_shield(config) as address:
            yield address
    finally:
        reset_shield_config()


@pytest.fixture
def router_session_signing_backend(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Install a local Router signing backend backed by a real Shield session bearer."""
    import contextunity.core.signing as signing

    def install(session_bearer: str) -> None:
        backend = ShieldSessionSigningBackend(session_bearer)

        def get_session_backend(**kwargs: object) -> ShieldSessionSigningBackend:
            del kwargs
            return backend

        monkeypatch.setattr(signing, "get_signing_backend", get_session_backend)

    return install


@pytest.fixture
async def shield_grpc_addr_without_master_key(
    shield_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> AsyncIterator[str]:
    """Serve the seeded Shield database in local mode without a trace protector."""
    from contextunity.shield.config import EncryptionBackendType, SecretBackendType, ShieldConfig

    _ = shield_grpc_addr
    config = ShieldConfig(
        dev_mode=True,
        local_mode=True,
        shield_db_path=str(tmp_path / "shield-inproc.db"),
        shield_secret_backend=SecretBackendType.SQLITE,
        shield_encryption_backend=EncryptionBackendType.PLAINTEXT,
    )
    monkeypatch.setattr(config.redis, "enabled", False)
    monkeypatch.setattr(config.redis, "url", "")
    async with _serve_shield(config) as address:
        yield address


@pytest.fixture
async def shield_grpc_addr_with_wrong_master_key(
    shield_grpc_addr: str,
    tmp_path: Path,
) -> AsyncIterator[str]:
    """Serve a database whose project signing key uses a mismatched master key."""
    import sqlite3

    from contextunity.shield.config import SecretBackendType, ShieldConfig
    from cryptography.fernet import Fernet

    _ = shield_grpc_addr
    wrong_master_key = Fernet.generate_key().decode()
    # Preserve bootstrap authentication so IssueSessionToken reaches signing-key decryption.
    connection = sqlite3.connect(tmp_path / "shield-inproc.db")
    try:
        connection.execute(
            "UPDATE project_keys SET hmac_secret_encrypted = ? WHERE project_id = ?",
            (Fernet(wrong_master_key.encode()).encrypt(b"test-secret-1234").decode(), "test-project"),
        )
        connection.commit()
    finally:
        connection.close()
    config = ShieldConfig(
        local_mode=True,
        shield_db_path=str(tmp_path / "shield-inproc.db"),
        shield_master_key=wrong_master_key,
        shield_secret_backend=SecretBackendType.SQLITE,
    )
    async with _serve_shield(config) as address:
        yield address


@pytest.fixture
def brain_grpc_command_counts() -> BrainGrpcCommandCounts:
    return BrainGrpcCommandCounts()


@pytest.fixture
async def brain_grpc_addr(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    brain_grpc_command_counts: BrainGrpcCommandCounts,
) -> AsyncIterator[str]:
    """BrainService with model-free deterministic semantic embeddings; isolated SQLite storage."""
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


@pytest.fixture
def brain_postgres_schema() -> str:
    """Return an isolated schema name for one live-Postgres Brain proof."""
    return f"inproc_brain_{uuid.uuid4().hex}"


@pytest.fixture
async def brain_grpc_addr_postgres(
    brain_postgres_dsn: str,
    brain_postgres_schema: str,
    brain_permission_config: BrainConfig,
) -> AsyncIterator[str]:
    """BrainService + BrainPermissionInterceptor backed by real Postgres/RLS.

    Skipped unless ``BRAIN_TEST_DSN`` is set, mirroring
    ``services/brain/tests/test_storage_parity.py``'s ``postgres_store``
    gating convention.
    """
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.core import brain_pb2_grpc

    server: grpc.aio.Server | None = None
    async with _migrated_postgres_store(dsn=brain_postgres_dsn, schema=brain_postgres_schema) as storage:
        try:
            servicer = BrainService(storage=storage)
            server = grpc.aio.server(
                interceptors=[BrainPermissionInterceptor(shield_url="", config=brain_permission_config)]
            )
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            yield f"127.0.0.1:{port}"
        finally:
            if server is not None:
                await server.stop(5.0)


@pytest.fixture
def admin_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("admin:all",),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )


@pytest.fixture
def admin_token_other_tenant(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("admin:all",),
        allowed_tenants=("tenant-b",),
        ttl_s=3600.0,
    )


@pytest.fixture
def trace_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("trace:write",),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )


@pytest.fixture
def memory_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )


@pytest.fixture
def memory_token_other_tenant(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("tenant-b",),
        ttl_s=3600.0,
    )


@pytest.fixture
def router_execution_ports() -> DispatcherExecutionPorts | None:
    """Use production Router execution ports unless a composed test overrides them."""
    return None


@pytest.fixture
async def router_grpc_addr(
    router_permission_config: RouterConfig,
    router_execution_ports: DispatcherExecutionPorts | None,
) -> AsyncIterator[str]:
    """DispatcherService + RouterPermissionInterceptor; no private graph seed."""
    from contextunity.core import router_pb2_grpc
    from contextunity.router.service.interceptors import RouterPermissionInterceptor

    dispatcher = DispatcherService(execution_ports=router_execution_ports)
    server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=router_permission_config)])
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


@pytest.fixture
async def registered_router_grpc_addr(
    router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[str]:
    """Router gRPC with graphs seeded through RegisterManifest."""
    skip_inproc_graph_compile(monkeypatch)
    await register_inproc_router_manifest(router_grpc_addr, token_builder)
    yield router_grpc_addr


@pytest.fixture
def test_trace_id() -> str:
    return str(uuid.uuid4())

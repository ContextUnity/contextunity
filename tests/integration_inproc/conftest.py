"""Shared fixtures: HMAC auth + ephemeral in-process gRPC servers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch

import grpc
import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.tokens import ProjectBound


@pytest.fixture
def brain_postgres_dsn(brain_test_dsn: str) -> str:
    """Expose the pytest-configured dedicated live Brain test endpoint."""
    return brain_test_dsn


@pytest.fixture(autouse=True)
def inproc_auth_env(monkeypatch: pytest.MonkeyPatch):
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
    from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
    from contextunity.router.core.config import reset_core_config as reset_router_config

    reset_auth_context()
    reset_core_config()
    reset_brain_config()
    reset_router_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret-1234")
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    monkeypatch.setenv("CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED", "false")

    config = get_core_config()
    monkeypatch.setattr(config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config, "shield_url", "")
    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config.synapses, "enabled", True)
    monkeypatch.setattr(brain_config.synapses, "outcome_resolver_enabled", True)

    # In-process tests don't have Redis — disable revocation checks
    from unittest.mock import AsyncMock as _AsyncMock

    from contextunity.core.security.interceptors import ServicePermissionInterceptor

    monkeypatch.setattr(ServicePermissionInterceptor, "_is_token_revoked", _AsyncMock(return_value=False))
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret-1234")

    set_project_identity(project_id="test-project", allowed_tenants=("test-project",))
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))
    try:
        yield
    finally:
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
async def worker_grpc_addr(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[str]:
    """WorkerService + WorkerPermissionInterceptor on an ephemeral port."""
    monkeypatch.setenv("WORKER_ENGINE", "temporal")

    with patch("contextunity.worker.service.get_config") as mock_get_config:
        cfg = MagicMock()
        cfg.worker_engine = "temporal"
        cfg.temporal_host = "localhost:7233"
        cfg.brain_endpoint = "localhost:50051"
        mock_get_config.return_value = cfg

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

            servicer = WorkerService()
            server = grpc.aio.server(interceptors=[WorkerPermissionInterceptor(shield_url="")])
            worker_pb2_grpc.add_WorkerServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            try:
                yield f"127.0.0.1:{port}"
            finally:
                await server.stop(5.0)


@pytest.fixture
async def shield_grpc_addr(tmp_path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[str]:
    """ShieldService + ShieldPermissionInterceptor; SQLite + plaintext crypto for CI."""
    db_path = tmp_path / "shield-inproc.db"
    monkeypatch.setenv("SHIELD_DB_PATH", str(db_path))
    monkeypatch.setenv("SHIELD_ENCRYPTION_BACKEND", "plaintext")
    monkeypatch.setenv("SHIELD_MASTER_KEY", "rH5KIBASIyJMMOLIqBtUkLXMFsDpsP1I1KbgayDrVMs=")

    from contextunity.core import shield_pb2_grpc
    from contextunity.core.permissions import Permissions
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.config import reset_config as reset_shield_config
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
    from contextunity.shield.service.shield_service import ShieldService

    reset_shield_config()
    config = load_shield_config()
    ShieldDB(
        config.shield_db_path,
        master_key=config.shield_master_key,
        dev_mode=config.dev_mode,
    ).create_project(
        "test-project",
        hmac_secret="test-secret-1234",
        permissions=[
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
            Permissions.SHIELD_CHECK,
            Permissions.BRAIN_READ,
        ],
    )
    servicer = ShieldService(config)
    server = grpc.aio.server(interceptors=[ShieldPermissionInterceptor(shield_url="")])
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)
        reset_shield_config()


@pytest.fixture
async def brain_grpc_addr(tmp_path) -> AsyncIterator[str]:
    """BrainService + BrainPermissionInterceptor; isolated SQLite-vec storage."""
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    storage = SqliteBrainStore(db_path=str(tmp_path / "brain-inproc.sqlite3"), vector_dim=8)
    servicer = BrainService(storage=storage)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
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
) -> AsyncIterator[str]:
    """BrainService + BrainPermissionInterceptor backed by real Postgres/RLS.

    Skipped unless ``BRAIN_TEST_DSN`` is set, mirroring
    ``services/brain/tests/unit/test_storage_parity.py``'s ``postgres_store``
    gating convention.
    """
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.postgres import PostgresBrainStore
    from contextunity.core import brain_pb2_grpc

    storage = PostgresBrainStore(
        dsn=brain_postgres_dsn,
        schema=brain_postgres_schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    server: grpc.aio.Server | None = None
    try:
        await storage.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
        servicer = BrainService(storage=storage)
        server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
        brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        yield f"127.0.0.1:{port}"
    finally:
        try:
            if server is not None:
                await server.stop(5.0)
        finally:
            try:
                await storage.close()
            finally:
                from psycopg import AsyncConnection, sql

                admin = await AsyncConnection.connect(brain_postgres_dsn, autocommit=True)
                try:
                    _ = await admin.execute(
                        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(brain_postgres_schema))
                    )
                finally:
                    await admin.close()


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
async def router_grpc_addr() -> AsyncIterator[str]:
    """DispatcherService + RouterPermissionInterceptor; graph path patched per-test."""
    from contextunity.core import router_pb2_grpc
    from contextunity.router.service.dispatcher_service import DispatcherService
    from contextunity.router.service.interceptors import RouterPermissionInterceptor

    dispatcher = DispatcherService()
    dispatcher._project_graphs["tenant-1"] = {
        "test_graph": "project:tenant-1:test_graph",
        "default": "project:tenant-1:test_graph",
    }
    dispatcher._project_router_callbacks["tenant-1"] = {
        "test_graph": ["allowed_node"],
    }

    server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="")])
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


@pytest.fixture
def test_trace_id() -> str:
    return str(uuid.uuid4())

"""Shared fixtures: HMAC auth + ephemeral in-process gRPC servers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch

import grpc
import pytest
from contextunity.core import ContextToken, TokenBuilder


@pytest.fixture(autouse=True)
def inproc_auth_env(monkeypatch: pytest.MonkeyPatch):
    """HMAC signing + project identity (matches contract smoke setup)."""
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.sdk.identity import set_project_identity
    from contextunity.core.signing import HmacBackend, set_signing_backend

    reset_core_config()
    monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret-1234")

    config = get_core_config()
    monkeypatch.setattr(config.security, "project_secret", "test-secret-1234")
    monkeypatch.setattr(config, "shield_url", "")

    # In-process tests don't have Redis — disable revocation checks
    from unittest.mock import AsyncMock as _AsyncMock

    from contextunity.core.security.interceptors import ServicePermissionInterceptor

    monkeypatch.setattr(ServicePermissionInterceptor, "_is_token_revoked", _AsyncMock(return_value=False))
    monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret-1234")

    set_project_identity(project_id="test-project", allowed_tenants=("test-project",))
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))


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

    from contextunity.core import shield_pb2_grpc
    from contextunity.core.security.interceptors import ServicePermissionInterceptor
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
    from contextunity.shield.service.shield_service import ShieldService

    _orig_shield_build = ShieldPermissionInterceptor._build_verifier_backend

    async def _shield_build_verifier_hybrid(self, token_str: str):
        """Production Shield verifies Ed25519 via ShieldDB; in-process CI uses HMAC tokens."""
        parts = token_str.rsplit(".", 2)
        if len(parts) == 3 and ":" in parts[0]:
            _pid, key_version = parts[0].split(":", 1)
            if "hmac" in key_version.lower():
                return await ServicePermissionInterceptor._build_verifier_backend(self, token_str)
        return await _orig_shield_build(self, token_str)

    monkeypatch.setattr(ShieldPermissionInterceptor, "_build_verifier_backend", _shield_build_verifier_hybrid)

    config = load_shield_config()
    servicer = ShieldService(config)
    server = grpc.aio.server(interceptors=[ShieldPermissionInterceptor(shield_url="")])
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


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

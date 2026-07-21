"""`contextunity auth login` → Shield → Brain — real end-to-end proof.

Stage B session tokens (Shield ``IssueSessionToken``, Ed25519-signed) are
distinct from Stage A local HMAC tokens (``local auth login``). This proves
the Production-with-Shield chain: a real Shield server issues a project-bound
session token, the CLI stores and forwards that bearer to a real protected
Brain handler, while a project HMAC token is rejected on the same handler.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator

import grpc
import pytest
from contextunity.shield.config import load_shield_config, reset_config
from cryptography.fernet import Fernet
from typer.testing import CliRunner

runner = CliRunner()

PROJECT_ID = "contextunity"
PROJECT_SECRET = "auth-stage-b-e2e-secret"


async def _async_false(self: object, token: object) -> bool:
    return False


def _provision_shield_project(db_path: str, master_key: str, dev_mode: bool) -> None:
    """Register a project + policy that can issue admin:read session tokens."""
    import json as _json
    import time

    from contextunity.core.permissions import Permissions
    from contextunity.shield.db import ShieldDB

    db = ShieldDB(db_path, master_key=master_key, dev_mode=dev_mode)
    db.create_project(
        PROJECT_ID,
        hmac_secret=PROJECT_SECRET,
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )
    # sync_project_policy blocks self-granting admin:read via its own API
    # (privilege-escalation guard) — an operator provisions this out-of-band.
    conn = db._conn()
    try:
        conn.execute(
            "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
            (_json.dumps([Permissions.ADMIN_READ, Permissions.SHIELD_SESSION_TOKEN_ISSUE]), time.time(), PROJECT_ID),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def shield_grpc_addr(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Real in-process Shield server with one provisioned project."""
    db_path = str(tmp_path / "shield-auth-e2e.db")
    monkeypatch.setenv("SHIELD_DB_PATH", db_path)
    monkeypatch.setenv("SHIELD_ENCRYPTION_BACKEND", "plaintext")

    # This is a production-mode Shield E2E test. Give its isolated database a
    # fresh encryption key rather than relying on DEV_MODE/plaintext storage.
    monkeypatch.setenv("SHIELD_MASTER_KEY", Fernet.generate_key().decode("ascii"))
    reset_config()
    config = load_shield_config()
    _provision_shield_project(config.shield_db_path, config.shield_master_key, config.dev_mode)

    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        from contextunity.core import shield_pb2_grpc
        from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
        from contextunity.shield.service.shield_service import ShieldService

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            servicer = ShieldService(config)
            server = grpc.aio.server(interceptors=[ShieldPermissionInterceptor(shield_url="")])
            shield_pb2_grpc.add_ShieldServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        loop.run_until_complete(_serve())

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    ready.wait(timeout=10)
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=10)
        reset_config()


@pytest.fixture
def brain_grpc_addr(tmp_path, shield_grpc_addr: str) -> Iterator[str]:
    """Real in-process Brain server that verifies Ed25519 session tokens via Shield."""
    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        from contextunity.brain.service.brain_service import BrainService
        from contextunity.brain.service.interceptors import BrainPermissionInterceptor
        from contextunity.brain.storage.sqlite import SqliteBrainStore
        from contextunity.core import brain_pb2_grpc

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            storage = SqliteBrainStore(db_path=str(tmp_path / "brain-auth-e2e.sqlite3"), vector_dim=8)
            servicer = BrainService(storage=storage)
            server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url=shield_grpc_addr)])
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        loop.run_until_complete(_serve())

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    ready.wait(timeout=10)
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=10)


def test_auth_login_session_token_authorizes_real_brain_call(
    shield_grpc_addr: str,
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    request: pytest.FixtureRequest,
):
    from contextunity.cli.config import reset_cli_config
    from contextunity.cli.main import app
    from contextunity.core.config import reset_core_config
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk import BrainClient
    from contextunity.core.security.interceptors import ServicePermissionInterceptor
    from contextunity.core.signing import HmacBackend
    from contextunity.core.tokens import ContextToken, ProjectBound

    monkeypatch.setattr(ServicePermissionInterceptor, "_is_token_revoked", _async_false, raising=True)
    monkeypatch.setenv("CU_PROJECT_SECRET", PROJECT_SECRET)
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", shield_grpc_addr)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    reset_cli_config()
    request.addfinalizer(reset_cli_config)
    reset_core_config()

    login_result = runner.invoke(app, ["auth", "login", "--profile", "e2e-remote", "--url", shield_grpc_addr])
    assert login_result.exit_code == 0, login_result.output
    assert "Logged in as profile 'e2e-remote'" in login_result.output

    status_result = runner.invoke(app, ["auth", "status", "--profile", "e2e-remote", "--json"])
    assert status_result.exit_code == 0, status_result.output
    status_payload = json.loads(status_result.output)
    assert status_payload["kind"] == "shield-session"
    assert "admin:read" in status_payload["permissions"]

    tenant_result = runner.invoke(
        app, ["tenant", "list", "--profile", "e2e-remote", "--url", brain_grpc_addr, "--json"]
    )
    assert tenant_result.exit_code == 0, tenant_result.output
    tenant_payload = json.loads(tenant_result.output)
    assert "tenants" in tenant_payload

    hmac_token = ContextToken(
        token_id="project-hmac-cross-mode",
        project_binding=ProjectBound(PROJECT_ID),
        permissions=(Permissions.ADMIN_READ,),
        allowed_tenants=(PROJECT_ID,),
    )

    async def _hmac_call() -> None:
        async with BrainClient(
            host=brain_grpc_addr,
            token=hmac_token,
            auth_backend=HmacBackend(PROJECT_ID, PROJECT_SECRET),
        ) as client:
            _ = await client.list_tenants()

    with pytest.raises(PlatformServiceError, match="UNAUTHENTICATED"):
        asyncio.run(_hmac_call())

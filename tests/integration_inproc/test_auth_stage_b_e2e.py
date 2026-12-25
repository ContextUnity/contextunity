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
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import pytest
from contextunity.shield.config import load_shield_config, reset_config
from cryptography.fernet import Fernet
from typer.testing import CliRunner

from tests.integration_inproc.loopback import serve_loopback
from tests.integration_inproc.threaded_server import serve_in_thread

runner = CliRunner()
pytestmark = pytest.mark.inproc

PROJECT_ID = "contextunity"
PROJECT_SECRET = "auth-stage-b-e2e-secret"


def _provision_shield_project(db_path: str, master_key: str, dev_mode: bool) -> None:
    """Register a project + policy that can issue admin:read session tokens."""
    from contextunity.core.permissions import Permissions
    from contextunity.shield.db import ShieldDB

    db = ShieldDB(db_path, master_key=master_key, dev_mode=dev_mode)
    db.create_project(
        PROJECT_ID,
        hmac_secret=PROJECT_SECRET,
        permissions=[Permissions.ADMIN_READ, Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )


@pytest.fixture
def shield_grpc_addr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Real in-process Shield server with one provisioned project."""
    from contextunity.core import shield_pb2_grpc
    from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
    from contextunity.shield.service.shield_service import ShieldService

    monkeypatch.setenv("SHIELD_DB_PATH", str(tmp_path / "shield-auth-e2e.db"))
    monkeypatch.setenv("SHIELD_ENCRYPTION_BACKEND", "plaintext")
    monkeypatch.setenv("SHIELD_MASTER_KEY", Fernet.generate_key().decode("ascii"))
    try:
        reset_config()
        config = load_shield_config()
        _provision_shield_project(config.shield_db_path, config.shield_master_key, config.dev_mode)

        def serve() -> AbstractAsyncContextManager[str]:
            return serve_loopback(
                lambda server: shield_pb2_grpc.add_ShieldServiceServicer_to_server(ShieldService(config), server),
                interceptors=[ShieldPermissionInterceptor(shield_url="")],
            )

        with serve_in_thread(serve) as address:
            yield address
    finally:
        reset_config()


@pytest.fixture
def brain_grpc_addr(tmp_path: Path, shield_grpc_addr: str) -> Iterator[str]:
    """Real in-process Brain server that verifies Ed25519 session tokens via Shield."""
    from contextunity.brain.core.config.main import load_config
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.config.models import RedisConfig

    def serve() -> AbstractAsyncContextManager[str]:
        storage = SqliteBrainStore(db_path=str(tmp_path / "brain-auth-e2e.sqlite3"), vector_dim=8)
        servicer = BrainService(storage=storage)
        config = load_config().model_copy(update={"local_mode": True, "redis": RedisConfig(enabled=False)})
        return serve_loopback(
            lambda server: brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server),
            interceptors=[BrainPermissionInterceptor(shield_url=shield_grpc_addr, config=config)],
        )

    try:
        reset_core_config()
        get_core_config().local_mode = True
        get_core_config().redis = RedisConfig(enabled=False)
        with serve_in_thread(serve) as address:
            yield address
    finally:
        reset_core_config()


def _configure_cli(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, *, shield: str, brain: str, credentials: Path
) -> None:
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    monkeypatch.setenv("CU_PROJECT_SECRET", PROJECT_SECRET)
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", shield)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain)
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(credentials))
    reset_cli_config()
    request.addfinalizer(reset_cli_config)
    reset_core_config()
    request.addfinalizer(reset_core_config)


async def _list_tenants_with_project_hmac(brain_addr: str) -> None:
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk import BrainClient
    from contextunity.core.signing import HmacBackend
    from contextunity.core.tokens import ContextToken, ProjectBound

    hmac_token = ContextToken(
        token_id="project-hmac-cross-mode",
        project_binding=ProjectBound(PROJECT_ID),
        permissions=(Permissions.ADMIN_READ,),
        allowed_tenants=(PROJECT_ID,),
    )
    async with BrainClient(
        host=brain_addr,
        token=hmac_token,
        auth_backend=HmacBackend(PROJECT_ID, PROJECT_SECRET),
    ) as client:
        _ = await client.list_tenants()


def test_auth_login_session_token_authorizes_real_brain_call(
    shield_grpc_addr: str,
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> None:
    from contextunity.cli.main import app
    from contextunity.core.exceptions import PlatformServiceError

    _configure_cli(
        monkeypatch,
        request,
        shield=shield_grpc_addr,
        brain=brain_grpc_addr,
        credentials=tmp_path / "credentials.json",
    )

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

    with pytest.raises(PlatformServiceError, match="UNAUTHENTICATED"):
        asyncio.run(_list_tenants_with_project_hmac(brain_grpc_addr))

"""Local Worker factory exposes permission denials through public gRPC."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core import TokenBuilder, WorkerClient
from contextunity.core.authz.context import reset_auth_context
from contextunity.core.config import reset_core_config
from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.tokens import ProjectBound
from contextunity.worker import local
from contextunity.worker.config import WorkerConfig

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_SECRET = "test-secret-1234"


@pytest.mark.asyncio
async def test_local_worker_denies_missing_permission_through_public_grpc(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "cfg"))
    cfg = WorkerConfig(
        shield_url="",
        port=unused_tcp_port,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret=_SECRET),
    )
    monkeypatch.setattr(local, "get_config", lambda: cfg)
    reset_auth_context()
    reset_core_config()
    set_project_identity(project_id="proj-a", allowed_tenants=("tenant-a",))
    set_signing_backend(HmacBackend("proj-a", _SECRET))
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.WORKER_READ,),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("proj-a"),
        ttl_s=3600.0,
    )
    server = await local.create_local_worker()
    try:
        await server.start()
        client = WorkerClient(host=f"127.0.0.1:{unused_tcp_port}", token=token)
        try:
            with pytest.raises(PlatformServiceError) as exc:
                await client.start_workflow(
                    workflow_type="MemorySynthesisWorkflow",
                    args=[],
                    wire={"tenant_id": "tenant-a"},
                )
        finally:
            await client.channel.close()
        assert "PERMISSION_DENIED" in str(exc.value)
    finally:
        await server.stop(grace=None)
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()

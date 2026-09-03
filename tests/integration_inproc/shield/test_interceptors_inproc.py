"""Shield interceptor behavior through the canonical production grpc.aio server."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import ShieldClient
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import HmacBackend
from contextunity.shield.service.interceptors import RPC_PERMISSION_MAP

from tests.integration_inproc.shield.tenant_transport_context import BearerToken, ShieldTransport, issue_bearer

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
async def configured_shield(shield: ShieldTransport) -> ShieldTransport:
    record = shield.create_project(
        "interceptor-project",
        hmac_secret="interceptor-project-bootstrap",
        permissions=[
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
            Permissions.SHIELD_CHECK,
            Permissions.SHIELD_PROJECT_KEY_ROTATE,
        ],
    )
    await shield.sync_project_policy(
        {"project_id": "interceptor-project", "action": "set_tenants", "allowed_tenants": ["interceptor-project"]},
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    return shield


def test_pki_rpcs_mapped() -> None:
    assert RPC_PERMISSION_MAP["IssueSessionToken"] == Permissions.SHIELD_SESSION_TOKEN_ISSUE
    assert RPC_PERMISSION_MAP["GetProjectPublicKey"] == Permissions.SHIELD_PROJECT_KEY_READ
    assert RPC_PERMISSION_MAP["RotateProjectKey"] == Permissions.SHIELD_PROJECT_KEY_ROTATE


@pytest.mark.asyncio
async def test_supplied_config_controls_real_transport_auth(configured_shield: ShieldTransport) -> None:
    bearer = await issue_bearer(
        configured_shield,
        project_id="interceptor-project",
        hmac_secret="interceptor-project-bootstrap",
        permissions=(Permissions.SHIELD_CHECK,),
        tenants=("interceptor-project",),
    )
    async with ShieldClient(host=configured_shield.address, token=BearerToken(bearer)) as client:
        result = await client.scan(content="safe")
    assert get_str(result, "severity") == "LOW"

    async with ShieldClient(host=configured_shield.address, token=BearerToken("not-a-valid-token")) as client:
        with pytest.raises(PlatformServiceError, match="UNAUTHENTICATED"):
            await client.scan(content="safe")


@pytest.mark.asyncio
async def test_public_rpc_auth_contours_use_production_interceptor(configured_shield: ShieldTransport) -> None:
    project = "interceptor-project"
    hmac_metadata = HmacBackend(project, "interceptor-project-bootstrap").get_auth_metadata()
    issued = await configured_shield.issue_session_token({"project_id": project}, hmac_metadata)
    assert get_str(issued, "session_token")

    public_key = await configured_shield.public_key(project)
    assert get_str(public_key, "kid") == f"{project}:session-v1"

    rotated = await configured_shield.rotate_project_key_raw({"project_id": project}, hmac_metadata)
    assert get_str(rotated, "kid") == f"{project}:session-v2"

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await configured_shield.scan_raw({"text": "safe"})
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED

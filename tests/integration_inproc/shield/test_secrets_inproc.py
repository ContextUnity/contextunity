"""Secret authorization through the production Shield grpc.aio seam."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import ShieldClient
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_int, get_str
from contextunity.core.signing import HmacBackend

from tests.integration_inproc.shield.tenant_transport_context import BearerToken, ShieldTransport

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT = "sample-project"
_HMAC = "sample-project-bootstrap"
_TENANT = "tenant-a"
_PATH = "tenant-a/api_keys/planner/model_secret_ref"


@pytest.fixture
async def shield(shield_transport: ShieldTransport) -> ShieldTransport:
    record = shield_transport.create_project(
        _PROJECT,
        hmac_secret=_HMAC,
        permissions=[
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
            Permissions.SHIELD_SECRETS_READ,
            Permissions.SHIELD_SECRETS_WRITE,
            f"shield:secrets:read:{_PATH}",
        ],
    )
    await shield_transport.sync_project_policy(
        {"project_id": _PROJECT, "action": "set_tenants", "allowed_tenants": [_TENANT, "tenant-b"]},
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    return shield_transport


async def _session(
    shield: ShieldTransport,
    *,
    project_id: str = _PROJECT,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...] = (_TENANT,),
    agent_id: str | None = None,
) -> str:
    requested: dict[str, object] = {
        "permissions": list(permissions),
        "allowed_tenants": list(tenants),
    }
    if agent_id is not None:
        requested["agent_id"] = agent_id
    response = await shield.issue_session_token(
        {
            "project_id": project_id,
            "requested_token": requested,
        },
        HmacBackend(project_id, _HMAC if project_id == _PROJECT else f"{project_id}-bootstrap").get_auth_metadata(),
    )
    token = get_str(response, "session_token")
    assert token
    return token


@pytest.mark.asyncio
async def test_get_secret_rejects_invalid_paths(shield: ShieldTransport) -> None:
    bearer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_READ,))
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.get_secret(path="a/b/c/d/e", tenant_id=_TENANT)


@pytest.mark.asyncio
async def test_put_secret_rejects_non_string_tags(shield: ShieldTransport) -> None:
    bearer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_WRITE,))
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await shield.put_secret_raw(
            {
                "path": "valid/path",
                "value": "secret",
                "tenant_id": _TENANT,
                "tags": {"keep": "yes", "drop": 1},
            },
            (("authorization", f"Bearer {bearer}"),),
        )
    assert error.value.code() == grpc.StatusCode.INTERNAL


@pytest.mark.asyncio
async def test_get_secret_requires_exact_path_scope(shield: ShieldTransport) -> None:
    bearer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_READ,))
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.get_secret(path=_PATH, tenant_id=_TENANT)


@pytest.mark.asyncio
async def test_get_secret_allows_exact_path_scope(shield: ShieldTransport) -> None:
    bearer = await _session(
        shield,
        permissions=(Permissions.SHIELD_SECRETS_READ, f"shield:secrets:read:{_PATH}"),
    )
    writer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_WRITE,))
    async with ShieldClient(host=shield.address, token=BearerToken(writer)) as client:
        await client.put_secret(path=_PATH, value="secret", tenant_id=_TENANT)
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        response = await client.get_secret(path=_PATH, tenant_id=_TENANT)
    assert get_str(response, "value") == "secret"


@pytest.mark.asyncio
async def test_get_secret_denies_unlisted_tenant_even_with_path_scope(shield: ShieldTransport) -> None:
    bearer = await _session(
        shield,
        permissions=(Permissions.SHIELD_SECRETS_READ, f"shield:secrets:read:{_PATH}"),
        tenants=("tenant-b",),
    )
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.get_secret(path=_PATH, tenant_id=_TENANT)


@pytest.mark.asyncio
async def test_get_prompt_requires_project_node_identity(shield: ShieldTransport) -> None:
    path = f"{_PROJECT}/prompts/planner"
    bearer = await _session(
        shield,
        permissions=(Permissions.SHIELD_SECRETS_READ,),
        agent_id="node:other:planner",
    )
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.get_secret(path=path, tenant_id=_TENANT)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", (f"{_PROJECT}/prompts/planner", f"{_PROJECT}/prompts/default/planner"))
async def test_get_prompt_requires_verified_project_owner(shield: ShieldTransport, path: str) -> None:
    record = shield.create_project(
        "other-project",
        hmac_secret="other-project-bootstrap",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_SECRETS_READ],
    )
    await shield.sync_project_policy(
        {"project_id": "other-project", "action": "set_tenants", "allowed_tenants": [_TENANT]},
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    bearer = await _session(
        shield,
        project_id="other-project",
        permissions=(Permissions.SHIELD_SECRETS_READ,),
    )
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.get_secret(path=path, tenant_id=_TENANT)


@pytest.mark.asyncio
async def test_get_prompt_allows_project_node_identity_without_prompt_scope(shield: ShieldTransport) -> None:
    path = f"{_PROJECT}/prompts/planner"
    bearer = await _session(
        shield,
        permissions=(Permissions.SHIELD_SECRETS_READ,),
        agent_id=f"node:{_PROJECT}:planner",
    )
    writer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_WRITE,))
    async with ShieldClient(host=shield.address, token=BearerToken(writer)) as client:
        await client.put_secret(path=path, value="canonical prompt", tenant_id=_TENANT)
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        response = await client.get_secret(path=path, tenant_id=_TENANT)
    assert get_str(response, "value") == "canonical prompt"


@pytest.mark.asyncio
async def test_put_secret_allows_coarse_write_scope(shield: ShieldTransport) -> None:
    bearer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_WRITE,))
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        response = await client.put_secret(
            path=f"{_PROJECT}/prompts/planner",
            value="prompt",
            tenant_id=_TENANT,
            tags={"type": "node_prompt"},
        )
    assert get_str(response, "status") == "ok"


@pytest.mark.asyncio
async def test_put_prompt_rejects_foreign_project_with_shared_tenant_even_for_admin(
    shield: ShieldTransport,
) -> None:
    record = shield.create_project(
        "attacker",
        hmac_secret="attacker-bootstrap",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_SECRETS_WRITE, "admin:all"],
    )
    await shield.sync_project_policy(
        {"project_id": "attacker", "action": "set_tenants", "allowed_tenants": ["shared-tenant"]},
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    bearer = await _session(
        shield,
        project_id="attacker",
        permissions=("admin:all", Permissions.SHIELD_SECRETS_WRITE),
        tenants=("shared-tenant",),
    )
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.put_secret(
                path="victim/prompts/default/planner",
                value="poisoned prompt",
                tenant_id="shared-tenant",
                tags={"type": "node_prompt"},
            )


@pytest.mark.asyncio
async def test_put_secret_denies_unlisted_tenant(shield: ShieldTransport) -> None:
    bearer = await _session(
        shield,
        permissions=(Permissions.SHIELD_SECRETS_WRITE,),
        tenants=("tenant-b",),
    )
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError):
            await client.put_secret(path=f"{_PROJECT}/prompts/planner", value="prompt", tenant_id=_TENANT)


@pytest.mark.asyncio
async def test_list_secrets_allows_coarse_read_scope(shield: ShieldTransport) -> None:
    bearer = await _session(shield, permissions=(Permissions.SHIELD_SECRETS_READ,))
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        response = await client.list_secrets(prefix="", tenant_id=_TENANT)
    assert response["secrets"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rotate_kwargs", "previous_invalidated"),
    (
        pytest.param({}, False, id="default"),
        pytest.param({"invalidate_previous": False}, False, id="false"),
        pytest.param({"invalidate_previous": True}, True, id="true"),
    ),
)
async def test_rotate_secret_version_readability_through_sdk(
    shield: ShieldTransport,
    rotate_kwargs: dict[str, bool],
    previous_invalidated: bool,
) -> None:
    bearer = await _session(
        shield,
        permissions=(
            Permissions.SHIELD_SECRETS_READ,
            Permissions.SHIELD_SECRETS_WRITE,
            f"shield:secrets:read:{_PATH}",
        ),
    )
    async with ShieldClient(host=shield.address, token=BearerToken(bearer)) as client:
        original = await client.put_secret(path=_PATH, value="original", tenant_id=_TENANT)
        rotated = await client.rotate_secret(
            path=_PATH,
            new_value="rotated",
            tenant_id=_TENANT,
            **rotate_kwargs,
        )
        previous = await client.get_secret(path=_PATH, version=get_int(original, "version"), tenant_id=_TENANT)
        current = await client.get_secret(path=_PATH, version=get_int(rotated, "new_version"), tenant_id=_TENANT)

    assert get_int(rotated, "old_version") == 1
    assert get_int(rotated, "new_version") == 2
    if previous_invalidated:
        assert get_str(previous, "error") == "not_found"
    else:
        assert get_int(previous, "version") == 1
        assert get_str(previous, "value") == "original"
    assert get_int(current, "version") == 2
    assert get_str(current, "value") == "rotated"

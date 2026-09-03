"""Public Shield secret RPC authorization and validation contracts."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import ShieldClient
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_dict_list, get_str

from tests.integration_inproc.shield.tenant_transport_context import BearerToken, ShieldTransport, issue_bearer

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT = "facade-project"
_HMAC = "facade-project-bootstrap"
_TENANT = "tenant-a"
_PATH = "service/credentials/access-token"


@pytest.fixture
async def shield(shield_transport: ShieldTransport) -> ShieldTransport:
    record = shield_transport.create_project(
        _PROJECT,
        hmac_secret=_HMAC,
        permissions=[
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
            Permissions.SHIELD_SECRETS_READ,
            Permissions.SHIELD_SECRETS_WRITE,
        ],
    )
    await shield_transport.sync_project_policy(
        {"project_id": _PROJECT, "action": "set_tenants", "allowed_tenants": [_TENANT]},
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    return shield_transport


async def _client(shield: ShieldTransport, permissions: tuple[str, ...]) -> ShieldClient:
    bearer = await issue_bearer(
        shield,
        project_id=_PROJECT,
        hmac_secret=_HMAC,
        permissions=permissions,
        tenants=(_TENANT,),
    )
    return ShieldClient(host=shield.address, token=BearerToken(bearer))


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ("put", "rotate"))
async def test_public_secret_writes_resolve_tenant_before_required_value_validation(
    shield: ShieldTransport, operation: str
) -> None:
    bearer = await issue_bearer(
        shield,
        project_id=_PROJECT,
        hmac_secret=_HMAC,
        permissions=(Permissions.SHIELD_SECRETS_WRITE,),
        tenants=(_TENANT,),
    )
    with pytest.raises(grpc.aio.AioRpcError) as error:
        if operation == "put":
            await shield.put_secret_raw(
                {"path": _PATH, "tenant_id": "tenant-b"}, (("authorization", f"Bearer {bearer}"),)
            )
        else:
            await shield.rotate_secret_raw(
                {"path": _PATH, "tenant_id": "tenant-b"}, (("authorization", f"Bearer {bearer}"),)
            )
    assert error.value.code() == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_public_secret_writes_require_permission_before_mutating(shield: ShieldTransport) -> None:
    writer = await _client(shield, (Permissions.SHIELD_SECRETS_WRITE,))
    await writer.put_secret(path=_PATH, value="original", tenant_id=_TENANT)
    await writer.close()

    reader = await _client(shield, (Permissions.SHIELD_SECRETS_READ,))
    with pytest.raises(PlatformServiceError):
        await reader.put_secret(path=_PATH, value="overwritten", tenant_id=_TENANT)
    with pytest.raises(PlatformServiceError):
        await reader.rotate_secret(path=_PATH, new_value="rotated", tenant_id=_TENANT)
    response = await reader.get_secret(path=_PATH, tenant_id=_TENANT)
    await reader.close()
    assert get_str(response, "value") == "original"


@pytest.mark.asyncio
async def test_public_get_secret_requires_read_permission_before_exposing_seeded_value(
    shield: ShieldTransport,
) -> None:
    writer = await _client(shield, (Permissions.SHIELD_SECRETS_WRITE,))
    await writer.put_secret(path=_PATH, value="original", tenant_id=_TENANT)
    await writer.close()
    writer_only = await _client(shield, (Permissions.SHIELD_SECRETS_WRITE,))
    with pytest.raises(PlatformServiceError):
        await writer_only.get_secret(path=_PATH, tenant_id=_TENANT)
    await writer_only.close()
    reader = await _client(shield, (Permissions.SHIELD_SECRETS_READ,))
    response = await reader.get_secret(path=_PATH, tenant_id=_TENANT)
    await reader.close()
    assert get_str(response, "value") == "original"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ("../untrusted", "secr#et"))
async def test_public_get_secret_rejects_invalid_paths_through_facade(shield: ShieldTransport, path: str) -> None:
    client = await _client(shield, (Permissions.SHIELD_SECRETS_READ,))
    with pytest.raises(PlatformServiceError, match="INTERNAL"):
        await client.get_secret(path=path, tenant_id=_TENANT)
    await client.close()


@pytest.mark.asyncio
async def test_public_secret_list_requires_read_permission_before_metadata(shield: ShieldTransport) -> None:
    writer = await _client(shield, (Permissions.SHIELD_SECRETS_WRITE,))
    await writer.put_secret(path=_PATH, value="original", tenant_id=_TENANT)
    await writer.close()
    writer_only = await _client(shield, (Permissions.SHIELD_SECRETS_WRITE,))
    with pytest.raises(PlatformServiceError):
        await writer_only.list_secrets(prefix="service", tenant_id=_TENANT)
    await writer_only.close()

    reader = await _client(shield, (Permissions.SHIELD_SECRETS_READ,))
    with pytest.raises(PlatformServiceError, match="INTERNAL"):
        await reader.list_secrets(prefix="../untrusted", tenant_id=_TENANT)
    response = await reader.list_secrets(prefix="service", tenant_id=_TENANT)
    await reader.close()
    secrets = get_dict_list(response, "secrets")
    assert len(secrets) == 1
    assert get_str(secrets[0], "path") == _PATH


@pytest.mark.asyncio
async def test_public_secret_writes_reject_traversal_before_backend_effect(shield: ShieldTransport) -> None:
    client = await _client(shield, (Permissions.SHIELD_SECRETS_WRITE,))
    with pytest.raises(PlatformServiceError, match="INTERNAL"):
        await client.put_secret(path="../untrusted", value="untrusted", tenant_id=_TENANT)
    with pytest.raises(PlatformServiceError, match="INTERNAL"):
        await client.rotate_secret(path="../untrusted", new_value="rotated", tenant_id=_TENANT)
    await client.close()
    reader = await _client(shield, (Permissions.SHIELD_SECRETS_READ,))
    response = await reader.list_secrets(tenant_id=_TENANT)
    await reader.close()
    assert response["secrets"] == []

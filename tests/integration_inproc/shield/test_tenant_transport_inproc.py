"""Shield tenant resolution through generated grpc.aio clients."""

from __future__ import annotations

from collections.abc import Sequence

import grpc
import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_bool, get_str

from tests.integration_inproc.shield.tenant_transport_context import ShieldTransport, issue_bearer

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT = "tenant-transport-project"
_HMAC = "tenant-transport-bootstrap"
_TENANT_A = "tenant-a"
_TENANT_B = "tenant-b"


@pytest.fixture
async def tenant_shield(shield_transport: ShieldTransport) -> ShieldTransport:
    record = shield_transport.create_project(
        _PROJECT,
        hmac_secret=_HMAC,
        permissions=[
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
            Permissions.SHIELD_CHECK,
            Permissions.SHIELD_SECRETS_READ,
            "admin:all",
        ],
    )
    await shield_transport.sync_project_policy(
        {"project_id": _PROJECT, "action": "set_tenants", "allowed_tenants": [_TENANT_A, _TENANT_B]},
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    return shield_transport


async def _metadata(
    shield: ShieldTransport,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
) -> Sequence[tuple[str, str]]:
    bearer = await issue_bearer(
        shield,
        project_id=_PROJECT,
        hmac_secret=_HMAC,
        permissions=permissions,
        tenants=tenants,
    )
    return (("authorization", f"Bearer {bearer}"),)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "permissions", "tenants", "payload", "expected_status"),
    (
        ("no_auth", (), (), {}, grpc.StatusCode.UNAUTHENTICATED),
        ("payload_cannot_replace_auth", (), (), {"tenant_id": _TENANT_A}, grpc.StatusCode.UNAUTHENTICATED),
        ("omitted_single", (Permissions.SHIELD_SECRETS_READ,), (_TENANT_A,), {}, None),
        (
            "omitted_multi",
            (Permissions.SHIELD_SECRETS_READ,),
            (_TENANT_A, _TENANT_B),
            {},
            grpc.StatusCode.PERMISSION_DENIED,
        ),
        (
            "matching_tenant",
            (Permissions.SHIELD_SECRETS_READ,),
            (_TENANT_A,),
            {"tenant_id": _TENANT_A},
            None,
        ),
        (
            "foreign_tenant",
            (Permissions.SHIELD_SECRETS_READ,),
            (_TENANT_A,),
            {"tenant_id": _TENANT_B},
            grpc.StatusCode.PERMISSION_DENIED,
        ),
        (
            "admin_all",
            ("admin:all", Permissions.SHIELD_SECRETS_READ),
            (_TENANT_A,),
            {"tenant_id": _TENANT_B},
            None,
        ),
        (
            "empty_scope",
            (Permissions.SHIELD_SECRETS_READ,),
            (),
            {"tenant_id": _TENANT_A},
            grpc.StatusCode.PERMISSION_DENIED,
        ),
    ),
)
async def test_generated_get_secret_resolves_tenant_fail_closed(
    tenant_shield: ShieldTransport,
    case: str,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    payload: dict[str, str],
    expected_status: grpc.StatusCode | None,
) -> None:
    """GetSecret derives tenant identity from verified generated-client metadata."""
    metadata: Sequence[tuple[str, str]] = ()
    if case != "no_auth" and case != "payload_cannot_replace_auth":
        metadata = await _metadata(tenant_shield, permissions, tenants)

    if expected_status is None:
        response = await tenant_shield.get_secret_raw(payload, metadata)
        assert get_str(response, "error") == "validation"
    else:
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await tenant_shield.get_secret_raw(payload, metadata)
        assert error.value.code() == expected_status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("permissions", "tenants", "payload", "expected_status"),
    (
        ((), (), {"text": "safe"}, grpc.StatusCode.UNAUTHENTICATED),
        ((Permissions.SHIELD_CHECK,), (_TENANT_A,), {"text": "safe", "tenant_id": _TENANT_A}, None),
        (
            (Permissions.SHIELD_CHECK,),
            (_TENANT_A,),
            {"text": "safe", "tenant_id": _TENANT_B},
            grpc.StatusCode.PERMISSION_DENIED,
        ),
        ((Permissions.SHIELD_CHECK,), (_TENANT_A,), {"text": "safe"}, None),
        ((Permissions.SHIELD_CHECK,), (_TENANT_A, _TENANT_B), {"text": "safe"}, None),
        ((Permissions.SHIELD_CHECK,), (), {"text": "safe"}, None),
    ),
)
async def test_generated_scan_preserves_tenant_scope_dimensions(
    tenant_shield: ShieldTransport,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    payload: dict[str, str],
    expected_status: grpc.StatusCode | None,
) -> None:
    """Scan permits omitted tenant claims but rejects an asserted foreign tenant."""
    metadata: Sequence[tuple[str, str]] = ()
    if permissions:
        metadata = await _metadata(tenant_shield, permissions, tenants)

    if expected_status is None:
        response = await tenant_shield.scan_raw(payload, metadata)
        assert get_bool(response, "allowed") is True
    else:
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await tenant_shield.scan_raw(payload, metadata)
        assert error.value.code() == expected_status

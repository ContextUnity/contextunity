"""SyncProjectPolicy ceilings are attenuation-only for project-held admin tokens."""

from __future__ import annotations

from pathlib import Path

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.shield.config import ShieldConfig
from contextunity.shield.db import ShieldDB
from contextunity.shield.helpers import request_payload
from contextunity.shield.service.shield_service import ShieldService, make_response
from tenant_transport_context import bearer_context

ContextUnit = contextunit_pb2.ContextUnit

_PROJECT = "policy-proj"
_PLATFORM_PERMISSIONS = ["brain:read"]
_PLATFORM_TENANTS = ["tenant-a", "tenant-b"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "field", "requested", "accepted"),
    [
        ("set_tenants", "allowed_tenants", ["tenant-a", "tenant-c"], False),
        ("set_tenants", "allowed_tenants", ["TENANT-A"], False),
        ("set_tenants", "allowed_tenants", ["tenant-a", _PROJECT], True),
        ("set_permissions", "permissions", ["brain:read", "brain:write"], False),
        ("set_permissions", "permissions", [], True),
    ],
    ids=["tenant-widen", "tenant-case-variant", "tenant-narrow-plus-own", "permission-widen", "permission-narrow"],
)
async def test_project_admin_token_cannot_widen_platform_ceiling(
    tmp_path: Path, action: str, field: str, requested: list[str], accepted: bool
) -> None:
    db_path = str(tmp_path / "shield.db")
    platform_db = ShieldDB(db_path, dev_mode=True)
    _ = platform_db.create_project(_PROJECT)
    _ = platform_db.update_policy(_PROJECT, only_permissions=_PLATFORM_PERMISSIONS, only_tenants=_PLATFORM_TENANTS)
    admin_token = platform_db.set_admin_token(_PROJECT)
    service = ShieldService(ShieldConfig(dev_mode=True, shield_db_path=db_path))

    context = bearer_context(admin_token)
    call = service.SyncProjectPolicy(
        make_response({"project_id": _PROJECT, "action": action, field: requested}), context
    )

    if accepted:
        assert request_payload(await call)["status"] == "ok"
    else:
        with pytest.raises(grpc.RpcError):
            _ = await call
        assert context.code() is grpc.StatusCode.PERMISSION_DENIED

    stored = platform_db.get_policy(_PROJECT)
    assert stored is not None
    if accepted:
        stored_values = stored.allowed_tenants if action == "set_tenants" else stored.allowed_permissions
        assert list(stored_values) == requested
    else:
        assert list(stored.allowed_tenants) == _PLATFORM_TENANTS
        assert list(stored.allowed_permissions) == _PLATFORM_PERMISSIONS

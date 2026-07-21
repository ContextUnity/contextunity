from unittest.mock import MagicMock

import grpc
import pytest
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.shield.service.shield_service import _resolve_tenant_id


class MockContext:
    """Async-shaped abort mirroring ``grpc.aio.ServicerContext``."""

    def __init__(self):
        self.aborted = False
        self.code = None
        self.details = None

    async def abort(self, code, details):
        self.aborted = True
        self.code = code
        self.details = details
        raise grpc.RpcError(details)


@pytest.mark.asyncio
async def test_resolve_tenant_id_rejects_missing_token():
    """Fail-closed: no verified auth token must raise UNAUTHENTICATED."""
    reset_auth_context()
    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing or invalid ContextToken"):
        await _resolve_tenant_id(ctx, None)

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_resolve_tenant_id_rejects_missing_token_even_with_payload_tenant():
    reset_auth_context()
    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing or invalid ContextToken"):
        await _resolve_tenant_id(ctx, "project1")

    assert ctx.code == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_resolve_tenant_id_uses_token_allowed_tenants_when_payload_omitted():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = ("project1",)
    mock_ctx.token.can_access_tenant.return_value = False
    set_auth_context(mock_ctx)

    ctx = MockContext()
    tenant_id = await _resolve_tenant_id(ctx, None)
    assert tenant_id == "project1"
    assert not ctx.aborted


@pytest.mark.asyncio
async def test_resolve_tenant_id_rejects_ambiguous_multi_tenant_without_payload():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = ("project1", "project2")
    mock_ctx.token.can_access_tenant.return_value = False
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="multiple allowed_tenants"):
        await _resolve_tenant_id(ctx, None)

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_resolve_tenant_id_allows_matching_payload_tenant():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = ("project1",)
    mock_ctx.token.can_access_tenant.return_value = True
    set_auth_context(mock_ctx)

    ctx = MockContext()
    tenant_id = await _resolve_tenant_id(ctx, "project1")
    assert tenant_id == "project1"
    assert not ctx.aborted


@pytest.mark.asyncio
async def test_resolve_tenant_id_rejects_payload_tenant_not_in_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = ("project1",)
    mock_ctx.token.can_access_tenant.return_value = False
    mock_ctx.token.has_permission.return_value = False  # non-admin token
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="outside token scope"):
        await _resolve_tenant_id(ctx, "other-tenant")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_resolve_tenant_id_admin_all_bypasses_allowed_tenants():
    """admin:all is a cross-tenant grant — it overrides the allowed_tenants
    membership check (consistent with ContextToken.can_access_tenant)."""
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = ("project1",)
    mock_ctx.token.can_access_tenant.return_value = True
    mock_ctx.token.has_permission.side_effect = lambda perm: perm == "admin:all"
    set_auth_context(mock_ctx)

    ctx = MockContext()
    tenant_id = await _resolve_tenant_id(ctx, "other-tenant")
    assert tenant_id == "other-tenant"
    assert not ctx.aborted


@pytest.mark.asyncio
async def test_resolve_tenant_id_rejects_invalid_tenant_with_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = ("project1",)
    mock_ctx.token.can_access_tenant.return_value = False
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="outside token scope"):
        await _resolve_tenant_id(ctx, "project1")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED

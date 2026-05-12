from unittest.mock import MagicMock

import grpc
import pytest
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.shield.service.shield_service import _validate_tenant_access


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
async def test_validate_tenant_access_rejects_missing_token():
    """Fail-closed: no verified auth token must raise UNAUTHENTICATED."""
    reset_auth_context()
    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing or invalid ContextToken"):
        await _validate_tenant_access(ctx, "")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_validate_tenant_access_rejects_missing_token_even_with_tenant():
    reset_auth_context()
    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing or invalid ContextToken"):
        await _validate_tenant_access(ctx, "project1")

    assert ctx.code == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_validate_tenant_access_rejects_empty_tenant_with_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.can_access_tenant.return_value = True
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing tenant_id"):
        await _validate_tenant_access(ctx, "")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_validate_tenant_access_allows_valid_tenant_with_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.can_access_tenant.return_value = True
    set_auth_context(mock_ctx)

    ctx = MockContext()
    await _validate_tenant_access(ctx, "project1")
    assert not ctx.aborted


@pytest.mark.asyncio
async def test_validate_tenant_access_rejects_invalid_tenant_with_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.can_access_tenant.return_value = False
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Tenant access denied"):
        await _validate_tenant_access(ctx, "project1")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED

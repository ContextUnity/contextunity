from unittest.mock import MagicMock

import grpc
import pytest
from contextunity.core.authz.context import VerifiedAuthContext, set_auth_context
from contextunity.shield.service.shield_service import _validate_tenant_access


class MockContext:
    def __init__(self):
        self.aborted = False
        self.code = None
        self.details = None

    def abort(self, code, details):
        self.aborted = True
        self.code = code
        self.details = details
        raise grpc.RpcError(details)


def test_validate_tenant_access_allows_empty_tenant_without_token():
    # Dev mode: no token
    set_auth_context(None)
    ctx = MockContext()
    # Should safely return without aborting
    _validate_tenant_access(ctx, "")
    assert not ctx.aborted


def test_validate_tenant_access_rejects_empty_tenant_with_token():
    # Prod mode: token is present
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.can_access_tenant.return_value = True
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing tenant_id"):
        _validate_tenant_access(ctx, "")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED


def test_validate_tenant_access_allows_valid_tenant_with_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.can_access_tenant.return_value = True
    set_auth_context(mock_ctx)

    ctx = MockContext()
    _validate_tenant_access(ctx, "project1")
    assert not ctx.aborted


def test_validate_tenant_access_rejects_invalid_tenant_with_token():
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.can_access_tenant.return_value = False
    set_auth_context(mock_ctx)

    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Tenant access denied"):
        _validate_tenant_access(ctx, "project1")

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED

"""Scan RPC tenant guard (v1alpha7 Phase E2).

Scan previously ignored the verified token entirely — any caller with
SHIELD_CHECK permission could scan text tagged with any tenant_id. Unlike
secrets:read:{tenant}/..., Scan has no tenant-namespaced resource, so a
token with no tenant scope at all (e.g. a service-level scanner) may
legitimately call Scan with no tenant claim. These tests pin: a bare token
is still required (fail-closed), and a tenant_id is only checked against
the token's allowed_tenants when the caller actually asserts one.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import grpc
import pytest
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.shield.config import ShieldConfig
from contextunity.shield.service.shield_service import ShieldService
from google.protobuf.struct_pb2 import Struct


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


def make_request(payload_dict):
    s = Struct()
    s.update(payload_dict)
    return SimpleNamespace(payload=s)


@pytest.fixture(autouse=True)
def _reset_auth_context():
    reset_auth_context()
    yield
    reset_auth_context()


@pytest.fixture
def service(tmp_path):
    config = ShieldConfig(dev_mode=True, shield_master_key="", shield_db_path=str(tmp_path / "shield.db"))
    return ShieldService(config)


def _set_token(*, allowed_tenants, can_access_tenant=True):
    mock_ctx = MagicMock(spec=VerifiedAuthContext)
    mock_ctx.token = MagicMock()
    mock_ctx.token.allowed_tenants = allowed_tenants
    mock_ctx.token.can_access_tenant.return_value = can_access_tenant
    mock_ctx.token.has_permission.return_value = False
    set_auth_context(mock_ctx)
    return mock_ctx.token


@pytest.mark.asyncio
async def test_scan_rejects_missing_token(service):
    """Fail-closed: no verified auth token must reject Scan, not silently run it."""
    ctx = MockContext()
    with pytest.raises(grpc.RpcError, match="Missing or invalid ContextToken"):
        await service.Scan(make_request({"text": "hello"}), ctx)
    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_scan_rejects_tenant_outside_token_scope(service):
    """A caller-supplied tenant_id outside the token's allowed_tenants must be denied."""
    _set_token(allowed_tenants=("tenant-a",), can_access_tenant=False)
    ctx = MockContext()

    with pytest.raises(grpc.RpcError, match="Tenant access denied"):
        await service.Scan(make_request({"text": "hello", "tenant_id": "tenant-b"}), ctx)

    assert ctx.aborted
    assert ctx.code == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_scan_allows_matching_tenant(service):
    """A caller-supplied tenant_id within the token's scope must proceed to the firewall check."""
    _set_token(allowed_tenants=("tenant-a",), can_access_tenant=True)
    ctx = MockContext()

    resp = await service.Scan(make_request({"text": "hello world", "tenant_id": "tenant-a"}), ctx)

    assert not ctx.aborted
    assert resp.payload["allowed"] is True


@pytest.mark.asyncio
async def test_scan_allows_single_tenant_token_with_no_payload_tenant(service):
    """No payload tenant_id: a single-tenant token proceeds without a membership check."""
    _set_token(allowed_tenants=("tenant-a",))
    ctx = MockContext()

    resp = await service.Scan(make_request({"text": "hello world"}), ctx)

    assert not ctx.aborted
    assert resp.payload["allowed"] is True


@pytest.mark.asyncio
async def test_scan_allows_multi_tenant_token_with_no_payload_tenant(service):
    """Scan has no tenant-namespaced resource: a multi-tenant token with no
    explicit tenant claim is allowed through, unlike secrets:read:{tenant}/...
    which requires an unambiguous tenant."""
    _set_token(allowed_tenants=("tenant-a", "tenant-b"))
    ctx = MockContext()

    resp = await service.Scan(make_request({"text": "hello world"}), ctx)

    assert not ctx.aborted
    assert resp.payload["allowed"] is True


@pytest.mark.asyncio
async def test_scan_allows_tenant_less_token_with_no_payload_tenant(service):
    """A service-level token with empty allowed_tenants and no payload tenant_id
    (e.g. a system-level scanner) must be allowed — regression guard for the
    real ShieldClient roundtrip covered by
    tests/integration_inproc/test_shield_inproc_grpc.py::test_scan_roundtrip_allowed."""
    _set_token(allowed_tenants=())
    ctx = MockContext()

    resp = await service.Scan(make_request({"text": "hello world"}), ctx)

    assert not ctx.aborted
    assert resp.payload["allowed"] is True

"""Local operator authorization profile tests."""

from contextunity.core.authz import authorize
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.permissions import Permissions
from contextunity.core.permissions.access import has_introspection_access
from contextunity.core.tokens import PlatformBound


def test_tenant_scoped_operator_can_read_protected_trace_detail() -> None:
    bearer, token, _expires_at = mint_local_operator_token(
        platform_secret="test-platform-secret",
        allowed_tenants=("tenant-a",),
    )
    auth = VerifiedAuthContext.from_token(token, bearer)

    allowed = authorize(auth, tenant_id="tenant-a", permission=Permissions.TRACE_READ)
    other_tenant = authorize(auth, tenant_id="tenant-b", permission=Permissions.TRACE_READ)
    lifecycle = authorize(
        auth,
        tenant_id="tenant-a",
        permission=Permissions.TRACE_ARTIFACT_LIFECYCLE,
    )

    assert token.project_binding == PlatformBound()
    assert token.allowed_tenants == ("tenant-a",)
    assert allowed.allowed
    assert other_tenant.denied
    assert lifecycle.denied
    assert not has_introspection_access(token.permissions, "sample_project")


def test_platform_operator_can_introspect_router_registrations() -> None:
    bearer, token, _expires_at = mint_local_operator_token(
        platform_secret="test-platform-secret",
    )
    auth = VerifiedAuthContext.from_token(token, bearer)
    decision = authorize(
        auth,
        tenant_id="tenant-a",
        permission=Permissions.ROUTER_INTROSPECT,
    )

    assert token.project_binding == PlatformBound()
    assert token.allowed_tenants == ()
    assert decision.allowed
    assert has_introspection_access(token.permissions, "sample_project")

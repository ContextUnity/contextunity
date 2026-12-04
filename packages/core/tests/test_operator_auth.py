"""Local operator authorization profile tests."""

import pytest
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


@pytest.mark.parametrize(
    ("allowed_tenants", "permissions"),
    [
        pytest.param(
            None,
            {
                "admin:all",
                "admin:read",
                "brain:read",
                "brain:write",
                "brain:embed",
                "docs:read",
                "docs:write",
                "trace:read",
                "trace:artifacts:read",
                "memory:read",
                "router:introspect",
            },
            id="platform-admin",
        ),
        pytest.param(
            ("tenant-a",),
            {"admin:read", "brain:read", "trace:read", "trace:artifacts:read", "memory:read"},
            id="tenant-scoped",
        ),
    ],
)
def test_local_operator_mint_grants_exactly_the_documented_permissions(
    allowed_tenants: tuple[str, ...] | None,
    permissions: set[str],
) -> None:
    """Neither local profile carries Router execution authority: it is project-bound (ADR-0017)."""
    _bearer, token, _expires_at = mint_local_operator_token(
        platform_secret="test-platform-secret",
        allowed_tenants=allowed_tenants,
    )

    assert set(token.permissions) == permissions
    assert token.project_binding == PlatformBound()
    assert not token.has_permission(Permissions.ROUTER_EXECUTE)
    assert not token.has_permission(Permissions.ROUTER_EXECUTE_TOOL)

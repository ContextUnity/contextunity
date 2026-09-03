"""Public token attenuation contract tests."""

from __future__ import annotations

import pytest
from contextunity.core import Permissions
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken, TokenBuilder

PermissionTuple = tuple[str, ...]
PermissionAttenuationCase = tuple[PermissionTuple, PermissionTuple]

PERMISSION_ATTENUATION_CASES: tuple[PermissionAttenuationCase, ...] = (
    (("brain:read", "memory:write"), ("brain:read",)),
    (("brain:read", "memory:write"), ("brain:read", "memory:write")),
    (("brain:read",), ()),
    (("admin:all",), ("admin:read", "admin:write", "admin:trace")),
    (("memory:write",), ("memory:read",)),
    (("brain:write",), ("brain:read",)),
    ((Permissions.ADMIN_ALL,), (Permissions.BRAIN_READ, Permissions.MEMORY_WRITE)),
    ((Permissions.GRAPH_DISPATCHER,), (Permissions.GRAPH_RAG,)),
)


class TestTokenBuilderAttenuation:
    """Exercise token derivation through the public TokenBuilder seam."""

    def test_derives_narrowed_permissions_and_tenants(self) -> None:
        parent = ContextToken(
            token_id="parent",
            permissions=("brain:read", "memory:write"),
            allowed_tenants=("tenant-a", "tenant-b"),
            user_id="user-1",
            agent_id="router",
        )

        child = TokenBuilder().attenuate(
            parent,
            permissions=("brain:read",),
            allowed_tenants=("tenant-a",),
            agent_id="worker",
        )

        assert child.permissions == ("brain:read",)
        assert child.allowed_tenants == ("tenant-a",)
        assert child.user_id == "user-1"
        assert child.agent_id == "worker"
        assert child.provenance == (">worker",)

    @pytest.mark.parametrize(
        ("parent_permissions", "requested_permissions"),
        PERMISSION_ATTENUATION_CASES,
        ids=[
            "subset",
            "exact",
            "empty-child",
            "admin-components",
            "write-implies-read",
            "brain-write-read",
            "admin-all-to-leaves",
            "dispatcher-to-rag",
        ],
    )
    def test_accepts_permission_attenuation(
        self,
        parent_permissions: PermissionTuple,
        requested_permissions: PermissionTuple,
    ) -> None:
        parent = ContextToken(token_id="parent", permissions=parent_permissions)

        child = TokenBuilder().attenuate(parent, permissions=requested_permissions)

        assert child.permissions == requested_permissions

    def test_inherits_parent_scopes_when_not_requested(self) -> None:
        parent = ContextToken(
            token_id="parent",
            permissions=("memory:write", "brain:read"),
            allowed_tenants=("tenant-a",),
        )

        child = TokenBuilder().attenuate(parent)

        assert child.permissions == ("memory:write", "brain:read")
        assert child.allowed_tenants == ("tenant-a",)

    def test_accepts_ancestor_permission_scope(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("tool:sql",))

        child = TokenBuilder().attenuate(parent, permissions=("tool:sql:read",))

        assert child.permissions == ("tool:sql:read",)

    def test_accepts_domain_wildcard_permission_scope(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("tool:*",))

        child = TokenBuilder().attenuate(parent, permissions=("tool:sql:admin",))

        assert child.permissions == ("tool:sql:admin",)

    def test_rejects_wrong_ancestor_scope(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("tool:cmd",))

        with pytest.raises(SecurityError):
            TokenBuilder().attenuate(parent, permissions=("tool:sql:read",))

    def test_rejects_wrong_wildcard_domain(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("tool:*",))

        with pytest.raises(SecurityError):
            TokenBuilder().attenuate(parent, permissions=("graph:rag",))

    def test_rejects_partial_ancestor_mismatch(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("a:x",))

        with pytest.raises(SecurityError):
            TokenBuilder().attenuate(parent, permissions=("a:b:c",))

    def test_accepts_mixed_wildcard_and_specific_permissions(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("tool:*", "brain:read"))

        child = TokenBuilder().attenuate(
            parent,
            permissions=("tool:sql:write", "brain:read"),
        )

        assert child.permissions == ("tool:sql:write", "brain:read")

    def test_rejects_permission_escalation(self) -> None:
        parent = ContextToken(token_id="parent", permissions=("brain:read",))

        with pytest.raises(SecurityError):
            TokenBuilder().attenuate(parent, permissions=("brain:read", "unauthorized"))

    def test_rejects_tenant_escalation(self) -> None:
        parent = ContextToken(
            token_id="parent",
            permissions=("brain:read",),
            allowed_tenants=("tenant-a",),
        )

        with pytest.raises(SecurityError):
            TokenBuilder().attenuate(parent, allowed_tenants=("tenant-b",))

    def test_allows_admin_tenant_escalation(self) -> None:
        parent = ContextToken(
            token_id="parent",
            permissions=("admin:all",),
            allowed_tenants=("tenant-a",),
        )

        child = TokenBuilder().attenuate(parent, allowed_tenants=("tenant-b",))

        assert child.allowed_tenants == ("tenant-b",)


pytestmark = pytest.mark.unit

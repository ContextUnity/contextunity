"""Tests for PolicyEngine."""

import pytest
from contextunity.core.tokens import ContextToken
from contextunity.shield.policy import (
    ContextCondition,
    OperationCondition,
    PermissionCondition,
    Policy,
    PolicyEngine,
    TenantCondition,
)


@pytest.fixture
def admin_token():
    return ContextToken(
        token_id="admin-001",
        permissions=("admin:read", "admin:write", "brain:read", "brain:write"),
        allowed_tenants=(),  # admin — all tenants
    )


@pytest.fixture
def reader_token():
    return ContextToken(
        token_id="reader-001",
        permissions=("brain:read", "commerce:read"),
        allowed_tenants=("tenant_b",),
    )


class TestPermissionCondition:
    def test_exact_match(self, reader_token) -> None:
        cond = PermissionCondition("brain:read")
        assert cond.evaluate(reader_token, {}) is True

    def test_exact_no_match(self, reader_token) -> None:
        cond = PermissionCondition("brain:write")
        assert cond.evaluate(reader_token, {}) is False

    def test_wildcard_match(self, admin_token) -> None:
        cond = PermissionCondition("admin:*")
        assert cond.evaluate(admin_token, {}) is True

    def test_wildcard_no_match(self, reader_token) -> None:
        cond = PermissionCondition("admin:*")
        assert cond.evaluate(reader_token, {}) is False


class TestTenantCondition:
    def test_literal_match(self, reader_token) -> None:
        cond = TenantCondition("tenant_b")
        assert cond.evaluate(reader_token, {}) is True

    def test_literal_no_match(self, reader_token) -> None:
        cond = TenantCondition("tenant_c")
        assert cond.evaluate(reader_token, {}) is False

    def test_admin_token_any_tenant(self, admin_token) -> None:
        cond = TenantCondition("anything")
        assert cond.evaluate(admin_token, {}) is True

    def test_context_reference(self, reader_token) -> None:
        cond = TenantCondition("context.tenant_id")
        assert cond.evaluate(reader_token, {"tenant_id": "tenant_b"}) is True
        assert cond.evaluate(reader_token, {"tenant_id": "tenant_c"}) is False


class TestOperationCondition:
    def test_match(self, reader_token) -> None:
        cond = OperationCondition("read")
        assert cond.evaluate(reader_token, {"operation": "read"}) is True

    def test_no_match(self, reader_token) -> None:
        cond = OperationCondition("write")
        assert cond.evaluate(reader_token, {"operation": "read"}) is False


class TestContextCondition:
    def test_equals(self, reader_token) -> None:
        cond = ContextCondition(field="resource", equals="/api/products")
        assert cond.evaluate(reader_token, {"resource": "/api/products"}) is True
        assert cond.evaluate(reader_token, {"resource": "/api/orders"}) is False

    def test_in_list(self, reader_token) -> None:
        cond = ContextCondition(field="agent_type", in_list=("showrunner", "archivist"))
        assert cond.evaluate(reader_token, {"agent_type": "showrunner"}) is True
        assert cond.evaluate(reader_token, {"agent_type": "hacker"}) is False

    def test_missing_field(self, reader_token) -> None:
        cond = ContextCondition(field="nonexistent", equals="val")
        assert cond.evaluate(reader_token, {}) is False

    def test_token_reference(self, reader_token) -> None:
        """context value compared against token attribute."""
        cond = ContextCondition(field="tenant_id", equals="token.allowed_tenants")
        assert cond.evaluate(reader_token, {"tenant_id": "tenant_b"}) is True
        assert cond.evaluate(reader_token, {"tenant_id": "tenant_c"}) is False


class TestPolicyEngine:
    def test_first_match_wins(self, admin_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="admin-all",
                    effect="allow",
                    conditions=(PermissionCondition("admin:*"),),
                ),
                Policy(name="deny-all", effect="deny", conditions=()),
            ]
        )
        result = engine.evaluate(admin_token)
        assert result.allowed is True
        assert result.matched_policy == "admin-all"

    def test_deny_effect(self, reader_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="deny-writes",
                    effect="deny",
                    conditions=(OperationCondition("write"),),
                ),
                Policy(
                    name="allow-reads",
                    effect="allow",
                    conditions=(PermissionCondition("brain:read"),),
                ),
            ]
        )
        result = engine.evaluate(reader_token, {"operation": "write"})
        assert result.allowed is False
        assert result.matched_policy == "deny-writes"

    def test_allow_after_deny_skip(self, reader_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="deny-writes",
                    effect="deny",
                    conditions=(OperationCondition("write"),),
                ),
                Policy(
                    name="allow-reads",
                    effect="allow",
                    conditions=(PermissionCondition("brain:read"),),
                ),
            ]
        )
        result = engine.evaluate(reader_token, {"operation": "read"})
        assert result.allowed is True
        assert result.matched_policy == "allow-reads"

    def test_default_deny(self, reader_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="admin-only",
                    effect="allow",
                    conditions=(PermissionCondition("admin:*"),),
                ),
            ]
        )
        result = engine.evaluate(reader_token)
        assert result.allowed is False
        assert result.matched_policy is None
        assert "default deny" in result.reason

    def test_default_allow(self, reader_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="admin-only",
                    effect="allow",
                    conditions=(PermissionCondition("admin:*"),),
                )
            ],
            default_effect="allow",
        )
        result = engine.evaluate(reader_token)
        assert result.allowed is True
        assert result.matched_policy is None

    def test_priority_ordering(self, admin_token) -> None:
        engine = PolicyEngine(
            [
                Policy(name="low-deny", effect="deny", conditions=(), priority=0),
                Policy(
                    name="high-allow",
                    effect="allow",
                    conditions=(PermissionCondition("admin:*"),),
                    priority=10,
                ),
            ]
        )
        result = engine.evaluate(admin_token)
        assert result.allowed is True
        assert result.matched_policy == "high-allow"

    def test_multiple_conditions_and_logic(self, reader_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="read-tenant_b",
                    effect="allow",
                    conditions=(
                        PermissionCondition("brain:read"),
                        TenantCondition("tenant_b"),
                        OperationCondition("read"),
                    ),
                ),
            ]
        )
        result = engine.evaluate(
            reader_token,
            {
                "operation": "read",
                "tenant_id": "tenant_b",
            },
        )
        assert result.allowed is True

    def test_evaluation_time_tracked(self, reader_token) -> None:
        engine = PolicyEngine(
            [
                Policy(
                    name="allow",
                    effect="allow",
                    conditions=(PermissionCondition("brain:read"),),
                ),
            ]
        )
        result = engine.evaluate(reader_token)
        assert result.evaluation_ms >= 0

    def test_empty_policies_default_deny(self, reader_token) -> None:
        engine = PolicyEngine([])
        result = engine.evaluate(reader_token)
        assert result.allowed is False

    def test_policies_property(self) -> None:
        policies = [
            Policy(name="a", effect="allow", conditions=()),
            Policy(name="b", effect="deny", conditions=()),
        ]
        engine = PolicyEngine(policies)
        assert len(engine.policies) == 2

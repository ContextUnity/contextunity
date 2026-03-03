"""Shield service contract tests.

Moved from contextrouter — these tests belong with contextshield.
"""

from __future__ import annotations

import inspect
import json

from contextcore.tokens import ContextToken

# ============================================================================
# 3. Shield API Contract — .check() NOT .scan()
# ============================================================================


class TestShieldAPIContract:
    """Verify Shield's public API matches documentation exactly."""

    def test_shield_has_check_method(self):
        """Shield.check() is the correct API — NOT .scan()."""
        from contextshield import Shield

        shield = Shield()
        assert hasattr(shield, "check"), "Shield must have .check() method"
        assert not hasattr(shield, "scan"), "Shield must NOT have .scan() — use .check()"

    def test_shield_check_signature(self):
        """Shield.check() must accept user_input and context params."""
        from contextshield import Shield

        sig = inspect.signature(Shield.check)
        params = list(sig.parameters.keys())
        assert "user_input" in params, "Shield.check must accept user_input"
        assert "context" in params, "Shield.check must accept context"

    def test_shield_check_returns_shield_result(self):
        """Shield.check() must return a ShieldResult."""
        from contextshield import Shield, ShieldResult

        shield = Shield()
        result = shield.check(user_input="Hello")
        assert isinstance(result, ShieldResult)

    def test_shield_result_has_correct_attributes(self):
        """ShieldResult must have allowed, blocked, reason, flags, latency_ms, severity."""
        from contextshield import Shield

        shield = Shield()
        result = shield.check(user_input="test")
        assert hasattr(result, "allowed")
        assert hasattr(result, "blocked")  # property
        assert hasattr(result, "reason")
        assert hasattr(result, "flags")
        assert hasattr(result, "latency_ms")
        assert hasattr(result, "severity")

    def test_shield_result_blocked_is_inverse_of_allowed(self):
        """ShieldResult.blocked must be the inverse of .allowed."""
        from contextshield import Shield

        shield = Shield()
        result = shield.check(user_input="Safe query")
        assert result.blocked == (not result.allowed)

    def test_shield_filter_or_raise_exists(self):
        """Shield.filter_or_raise() must exist as a convenience method."""
        from contextshield import Shield

        assert hasattr(Shield, "filter_or_raise")

    def test_shield_blocked_error_type(self):
        """ShieldBlockedError must be importable and be an Exception."""
        from contextshield import ShieldBlockedError

        assert issubclass(ShieldBlockedError, Exception)


# ============================================================================
# 7. PolicyEngine Condition Contracts
# ============================================================================


class TestPolicyEngineConditionContracts:
    """Verify every condition type evaluates correctly against ContextToken."""

    def test_permission_condition_exact_match(self):
        from contextshield.policy import PermissionCondition

        cond = PermissionCondition("catalog:read")
        token = ContextToken(token_id="t1", permissions=("catalog:read",))
        assert cond.evaluate(token, {})

    def test_permission_condition_wildcard(self):
        from contextshield.policy import PermissionCondition

        cond = PermissionCondition("admin:*")
        token = ContextToken(token_id="t1", permissions=("admin:users", "admin:config"))
        assert cond.evaluate(token, {})

    def test_permission_condition_no_match(self):
        from contextshield.policy import PermissionCondition

        cond = PermissionCondition("catalog:write")
        token = ContextToken(token_id="t1", permissions=("catalog:read",))
        assert not cond.evaluate(token, {})

    def test_tenant_condition_literal(self):
        from contextshield.policy import TenantCondition

        cond = TenantCondition("nszu")
        token = ContextToken(token_id="t1", allowed_tenants=("nszu",))
        assert cond.evaluate(token, {})

    def test_tenant_condition_context_reference(self):
        """TenantCondition('context.tenant_id') resolves from context dict."""
        from contextshield.policy import TenantCondition

        cond = TenantCondition("context.tenant_id")
        token = ContextToken(token_id="t1", allowed_tenants=("nszu",))
        assert cond.evaluate(token, {"tenant_id": "nszu"})
        assert not cond.evaluate(token, {"tenant_id": "other"})

    def test_operation_condition(self):
        from contextshield.policy import OperationCondition

        cond = OperationCondition("read")
        token = ContextToken(token_id="t1")
        assert cond.evaluate(token, {"operation": "read"})
        assert not cond.evaluate(token, {"operation": "write"})

    def test_context_condition_equals(self):
        from contextshield.policy import ContextCondition

        cond = ContextCondition(field="source", equals="api")
        token = ContextToken(token_id="t1")
        assert cond.evaluate(token, {"source": "api"})
        assert not cond.evaluate(token, {"source": "web"})

    def test_context_condition_in_list(self):
        from contextshield.policy import ContextCondition

        cond = ContextCondition(field="env", in_list=("prod", "staging"))
        token = ContextToken(token_id="t1")
        assert cond.evaluate(token, {"env": "prod"})
        assert not cond.evaluate(token, {"env": "dev"})

    def test_policy_engine_default_deny(self):
        """With no matching policies, default_effect='deny' must deny."""
        from contextshield.policy import PolicyEngine

        engine = PolicyEngine([], default_effect="deny")
        token = ContextToken(token_id="t1", permissions=("test",))
        result = engine.evaluate(token)
        assert not result.allowed
        assert result.matched_policy is None

    def test_policy_engine_default_allow(self):
        """With no matching policies, default_effect='allow' must allow."""
        from contextshield.policy import PolicyEngine

        engine = PolicyEngine([], default_effect="allow")
        token = ContextToken(token_id="t1")
        result = engine.evaluate(token)
        assert result.allowed

    def test_policy_engine_priority_ordering(self):
        """Higher priority policies should be evaluated first."""
        from contextshield.policy import PermissionCondition, Policy, PolicyEngine

        engine = PolicyEngine(
            [
                Policy(
                    name="low-priority-deny",
                    effect="deny",
                    conditions=(PermissionCondition("test"),),
                    priority=1,
                ),
                Policy(
                    name="high-priority-allow",
                    effect="allow",
                    conditions=(PermissionCondition("test"),),
                    priority=10,
                ),
            ]
        )
        token = ContextToken(token_id="t1", permissions=("test",))
        result = engine.evaluate(token)
        assert result.allowed
        assert result.matched_policy == "high-priority-allow"


# ============================================================================
# 9. Audit Trail Event Contract
# ============================================================================


class TestAuditEventContract:
    """Verify AuditEvent types cover full security lifecycle."""

    def test_all_event_types_exist(self):
        """AuditEventType must cover shield, token, policy, delegation, key, and pii events."""
        from contextshield.audit import AuditEventType

        required = [
            "SHIELD_CHECK",
            "SHIELD_BLOCK",
            "TOKEN_MINT",
            "TOKEN_VERIFY",
            "TOKEN_VERIFY_FAIL",
            "TOKEN_REVOKE",
            "POLICY_EVALUATE",
            "POLICY_DENY",
            "DELEGATION_CREATE",
            "DELEGATION_ATTENUATE",
            "KEY_ROTATE",
            "KEY_GENERATE",
            "PII_MASK",
            "PII_UNMASK",
            "PII_LEAK_DETECTED",
        ]
        for name in required:
            assert hasattr(AuditEventType, name), f"Missing AuditEventType: {name}"

    def test_event_serialization_round_trip(self):
        """AuditEvent.to_dict() must include event_type as string value."""

        from contextshield.audit import AuditEvent, AuditEventType

        event = AuditEvent(
            event_type=AuditEventType.TOKEN_MINT,
            actor="admin",
            tenant="nszu",
            details={"token_id": "t1"},
        )
        d = event.to_dict()
        assert d["event_type"] == "token.mint"
        assert d["actor"] == "admin"

        j = event.to_json()
        parsed = json.loads(j)
        assert parsed["event_type"] == "token.mint"

    def test_audit_trail_log_shield_check(self):
        """AuditTrail.log_shield_check() must accept all documented params."""
        from contextshield.audit import AuditTrail

        trail = AuditTrail(enabled=True)
        # Should not raise
        trail.log_shield_check(
            allowed=True,
            flags=["injection"],
            latency_ms=1.5,
            request_id="r1",
            actor="user",
            tenant="nszu",
            input_preview="test",
        )

    def test_audit_trail_log_token_operation(self):
        """AuditTrail.log_token_operation() must accept operation, token_id, actor, etc."""
        from contextshield.audit import AuditTrail

        trail = AuditTrail(enabled=True)
        trail.log_token_operation(
            "mint",
            token_id="tok-123",
            actor="admin",
            tenant="traverse",
            request_id="r2",
        )

    def test_audit_trail_log_policy_decision(self):
        """AuditTrail.log_policy_decision() must accept effect, policy_name, permissions."""
        from contextshield.audit import AuditTrail

        trail = AuditTrail(enabled=True)
        trail.log_policy_decision(
            effect="deny",
            policy_name="rate-limit",
            permissions=["write"],
            actor="user",
            tenant="nszu",
        )


class TestShieldExportConsistency:
    """Verify that all __all__ exports are actually importable."""

    def test_contextshield_exports(self):
        """Every item in contextshield.__all__ must be importable."""
        import contextshield

        for name in contextshield.__all__:
            assert hasattr(contextshield, name), f"contextshield.__all__ lists '{name}' but it's not importable"


class TestShieldCrossServiceConsistency:
    """Verify shared types work across services."""

    def test_shield_policy_uses_contextcore_token(self):
        """Shield's PolicyEngine must use the same ContextToken from contextcore."""
        from contextshield.policy import PermissionCondition, Policy, PolicyEngine

        # Create a token from contextcore
        token = ContextToken(token_id="cross-svc", permissions=("test",))
        engine = PolicyEngine(
            [
                Policy(name="test", effect="allow", conditions=(PermissionCondition("test"),)),
            ]
        )
        # Must work — proves same class
        result = engine.evaluate(token)
        assert result.allowed

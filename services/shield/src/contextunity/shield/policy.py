"""Evaluate ordered token and request-context conditions for allow/deny decisions.

The engine evaluates permission, tenant, operation, local-time, and context
conditions in policy order, returning decision metadata.

Example::

    engine = PolicyEngine([
        Policy(name="admin-all", effect="allow",
               conditions=[PermissionCondition("admin:*")]),
        Policy(name="read-only-after-hours", effect="deny",
               conditions=[OperationCondition("write"),
                           TimeCondition(after_hour=18, before_hour=9)]),
    ])
    result = engine.evaluate(token, context)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.tokens import ContextToken

logger = get_contextunit_logger(__name__)

# =========================================
# Conditions
# =========================================

ContextValues = dict[str, object]


@dataclass(frozen=True)
class PermissionCondition:
    """Match if token has the specified permission.

    Supports wildcard: "admin:*" matches any permission starting with "admin:".
    """

    permission: str

    def evaluate(self, token: ContextToken, _context: ContextValues) -> bool:
        """Match the required permission against the token.

        Args:
            token: Caller token whose permissions are checked.
            _context: Request context supplied to the condition interface.

        Returns:
            ``True`` when a literal permission is granted, or a ``:*`` rule
            matches the prefix of any token permission.
        """
        if self.permission.endswith(":*"):
            prefix = self.permission[:-1]  # "admin:" from "admin:*"
            return any(p.startswith(prefix) for p in token.permissions)
        return token.has_permission(self.permission)


@dataclass(frozen=True)
class TenantCondition:
    """Match if token can access the specified tenant.

    tenant can be:
    - A literal tenant ID: "tenant_a"
    - A context reference: "context.tenant_id" (resolved at evaluation)

    An empty token tenant scope is treated as unrestricted when any permission
    starts with ``admin:``; otherwise ``ContextToken.can_access_tenant`` decides.
    """

    tenant: str

    def evaluate(self, token: ContextToken, context: ContextValues) -> bool:
        """Resolve a tenant and check token access to it.

        Args:
            token: Caller token whose tenant scope is checked.
            context: Values used by ``context.<field>`` tenant references.

        Returns:
            ``False`` for a missing or non-string tenant; otherwise the token's
            tenant decision, including the empty-scope admin shortcut.
        """
        tenant_id = self.tenant
        if tenant_id.startswith("context."):
            key = tenant_id[len("context.") :]
            context_value = context.get(key, "")
            tenant_id = context_value if isinstance(context_value, str) else ""
        if not tenant_id:
            return False
        if not token.allowed_tenants and any(perm.startswith("admin:") for perm in token.permissions):
            return True
        return token.can_access_tenant(tenant_id)


@dataclass(frozen=True)
class OperationCondition:
    """Match if requested operation matches."""

    operation: str  # "read", "write", etc.

    def evaluate(self, _token: ContextToken, context: ContextValues) -> bool:
        """Compare the request's ``operation`` field with this condition.

        Args:
            _token: Caller token supplied to the condition interface.
            context: Request fields containing an optional operation.

        Returns:
            ``True`` when the operation values are equal.
        """
        return context.get("operation") == self.operation


@dataclass(frozen=True)
class TimeCondition:
    """Match if the host's local clock hour is within the specified window.

    Useful for deny rules: "deny writes after 18:00 and before 09:00".

    If after_hour > before_hour, the window wraps midnight
    (e.g., after_hour=18, before_hour=9 means 18:00-09:00).
    """

    after_hour: int = 0  # Hour (0-23) — start of window
    before_hour: int = 24  # Hour (0-23) — end of window

    def evaluate(self, _token: ContextToken, _context: ContextValues) -> bool:
        """Check the current local hour against the configured window.

        Args:
            _token: Caller token supplied to the condition interface.
            _context: Request context supplied to the condition interface.

        Returns:
            ``True`` when the hour falls in the half-open window, including
            windows that wrap midnight.
        """
        import datetime

        now = datetime.datetime.now()
        hour = now.hour
        if self.after_hour <= self.before_hour:
            return self.after_hour <= hour < self.before_hour
        else:
            # Wraps midnight: after_hour=18, before_hour=9 → 18-23 or 0-8
            return hour >= self.after_hour or hour < self.before_hour


@dataclass(frozen=True)
class ContextCondition:
    """Match if a context field equals a specific value or is in a list."""

    field: str
    equals: str | None = None
    in_list: tuple[str, ...] | None = None

    def evaluate(self, token: ContextToken, context: ContextValues) -> bool:
        """Compare a context field with a literal, list, or token field.

        Args:
            token: Source of values for ``token.<field>`` comparisons.
            context: Request fields containing the value to check.

        Returns:
            ``True`` when the field exists and the configured comparison
            succeeds; ``False`` when no comparison is configured.
        """
        value = context.get(self.field)
        if value is None:
            return False
        if self.equals is not None:
            # Support token field references
            if self.equals.startswith("token."):
                attr = self.equals[len("token.") :]
                ref_obj: object = getattr(token, attr, None)
                if isinstance(ref_obj, (list, tuple)):
                    return value in ref_obj
                return value == ref_obj
            return value == self.equals
        if self.in_list is not None:
            return value in self.in_list
        return False


# Union of all condition types
Condition = PermissionCondition | TenantCondition | OperationCondition | TimeCondition | ContextCondition

# =========================================
# Policy
# =========================================


@dataclass(frozen=True)
class Policy:
    """A single authorization rule.

    All conditions must match (AND logic) for the policy to apply.
    First matching policy wins (ordered evaluation).

    Args:
        name: Human-readable policy name (for audit).
        effect: "allow" or "deny".
        conditions: All conditions must match for this policy to apply.
        priority: Higher priority policies are evaluated first.
    """

    name: str
    effect: Literal["allow", "deny"]
    conditions: tuple[Condition, ...] = ()
    priority: int = 0

    def matches(self, token: ContextToken, context: ContextValues) -> bool:
        """Check if ALL conditions match.

        Args:
            token: Caller token passed to each condition.
            context: Request fields passed to each condition.

        Returns:
            ``True`` when every condition matches, including an empty set.
        """
        return all(c.evaluate(token, context) for c in self.conditions)


# =========================================
# Policy Result
# =========================================


@dataclass(frozen=True)
class PolicyResult:
    """Result of a policy evaluation.

    Carries the decision, matched policy name, reason, and elapsed time.
    """

    allowed: bool
    matched_policy: str | None = None
    reason: str = ""
    evaluation_ms: float = 0.0


# =========================================
# Engine
# =========================================


class PolicyEngine:
    """Declarative policy engine.

    Evaluates ordered policies against token + context.
    First matching policy determines the outcome (allow/deny).

    If no policy matches, the configured default effect applies (DENY by default).

    Args:
        policies: Ordered list of policies. Higher priority first,
                  then by insertion order.
        default_effect: Effect when no policy matches ("deny" or "allow").
    """

    _policies: list[Policy]
    _default_effect: Literal["allow", "deny"]

    def __init__(
        self,
        policies: list[Policy],
        *,
        default_effect: Literal["allow", "deny"] = "deny",
    ) -> None:
        """Order policies by priority and set the unmatched-request decision.

        Args:
            policies: Policies to evaluate; equal priorities preserve input order.
            default_effect: Decision when no policy matches, defaulting to deny.
        """
        # Sort by priority (descending), stable sort preserves insertion order
        self._policies = sorted(policies, key=lambda p: -p.priority)
        self._default_effect = default_effect

    @property
    def policies(self) -> list[Policy]:
        """Return a copy of policies in evaluation order.

        Returns:
            New list sorted by descending priority; equal priorities retain
            their input order.
        """
        return list(self._policies)

    def evaluate(
        self,
        token: ContextToken,
        context: ContextValues | None = None,
    ) -> PolicyResult:
        """Evaluate policies against token and context.

        Args:
            token: ContextToken to evaluate.
            context: Request context (operation, resource, tenant, etc.).

        Returns:
            PolicyResult with allow/deny decision and audit info.
        """
        ctx = context or {}
        start = time.monotonic()

        for policy in self._policies:
            if policy.matches(token, ctx):
                elapsed = (time.monotonic() - start) * 1000
                result = PolicyResult(
                    allowed=(policy.effect == "allow"),
                    matched_policy=policy.name,
                    reason=f"Matched policy '{policy.name}' (effect={policy.effect})",
                    evaluation_ms=elapsed,
                )
                logger.debug(
                    "Policy decision: %s by '%s' (%.2fms)",
                    policy.effect,
                    policy.name,
                    elapsed,
                )
                return result

        elapsed = (time.monotonic() - start) * 1000
        return PolicyResult(
            allowed=(self._default_effect == "allow"),
            matched_policy=None,
            reason=f"No policy matched — default {self._default_effect}",
            evaluation_ms=elapsed,
        )


__all__ = [
    "PolicyEngine",
    "Policy",
    "PolicyResult",
    "PermissionCondition",
    "TenantCondition",
    "OperationCondition",
    "TimeCondition",
    "ContextCondition",
    "Condition",
]

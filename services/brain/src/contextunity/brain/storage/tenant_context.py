"""Concrete tenant authority for ordinary Brain storage access."""

from __future__ import annotations

from contextunity.core.tenant_policy import is_concrete_tenant_id

from contextunity.brain.core.exceptions import BrainValidationError


def require_concrete_tenant_id(tenant_id: object) -> str:
    """Reject non-tenant and wildcard identities before storage access."""
    if not isinstance(tenant_id, str) or not is_concrete_tenant_id(tenant_id):
        raise BrainValidationError("Storage context requires a concrete tenant_id")
    return tenant_id


__all__ = ("require_concrete_tenant_id",)

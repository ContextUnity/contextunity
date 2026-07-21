"""Canonical fail-closed tenant resolution for Router execution paths."""

from __future__ import annotations

from contextunity.core import ContextToken
from contextunity.core.authz import resolve_token_tenant as _resolve_token_tenant


def resolve_token_tenant(
    token: ContextToken | None,
    *,
    requested_tenant_id: str | None = None,
    boundary: str = "Router execution",
) -> str:
    """Resolve one authorized tenant without list-order guessing."""
    return _resolve_token_tenant(
        token,
        requested_tenant_id=requested_tenant_id,
        boundary=boundary,
    )


__all__ = ["resolve_token_tenant"]

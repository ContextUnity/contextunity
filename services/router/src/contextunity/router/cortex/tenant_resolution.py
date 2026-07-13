"""Canonical fail-closed tenant resolution for Router execution paths."""

from __future__ import annotations

from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError


def resolve_token_tenant(
    token: ContextToken | None,
    *,
    requested_tenant_id: str | None = None,
    boundary: str = "Router execution",
) -> str:
    """Resolve one authorized tenant without list-order guessing."""
    if token is None:
        raise SecurityError(message=f"{boundary} requires a valid ContextToken")
    allowed = tuple(token.allowed_tenants)
    if requested_tenant_id:
        if token.can_access_tenant(requested_tenant_id):
            return requested_tenant_id
        raise SecurityError(
            message=(
                f"{boundary} tenant {requested_tenant_id!r} is not granted by the execution token"
            )
        )
    if len(allowed) == 1:
        return allowed[0]
    if not allowed:
        raise SecurityError(
            message=(
                f"{boundary} tenant is ambiguous: token has no allowed_tenants; "
                "explicit authorization is required"
            )
        )
    raise SecurityError(
        message=(
            f"{boundary} tenant is ambiguous: token has multiple allowed_tenants; "
            "provide an explicit authorized tenant_id or narrow the execution token"
        )
    )


__all__ = ["resolve_token_tenant"]

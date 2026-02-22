"""View Service → Admin token factory.

Provides a single-source ContextToken for all ContextView calls to the
Admin gRPC API (Brain, Worker, etc.). Every AdminClient should use this token.

Usage::

    from contextunity.api.admin_token import get_view_admin_token

    client = AdminClient(endpoint=endpoint, token=get_view_admin_token())
"""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.tokens import mint_service_token

__all__ = ["get_view_admin_token"]

_PERMISSIONS = (
    Permissions.BRAIN_READ,
    Permissions.TRACE_READ,
    Permissions.ADMIN_READ,
)


def get_view_admin_token():
    """Return a cached ContextToken for ContextView → Admin/Brain calls.

    Grants the minimal set of permissions needed by the View service:
    - brain:read       — read traces, agents, facts for dashboard rendering
    - trace:read       — trace detail views
    - admin:read       — health, metrics, service status

    Token has a 5-minute TTL (shorter than default for admin operations).
    """
    return mint_service_token(
        "view-admin-service",
        permissions=_PERMISSIONS,
        ttl_s=300,  # 5 minutes — shorter for admin operations
    )

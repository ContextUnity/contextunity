"""View Service → Admin token factory.

Provides a single-source ContextToken for all ContextView calls to the
Admin gRPC API (Brain, Worker, etc.). Every AdminClient should use this token.

Usage::

    from contextunity.api.admin_token import get_view_admin_token

    client = AdminClient(endpoint=endpoint, token=get_view_admin_token())
"""

from __future__ import annotations

import time

from contextcore.permissions import Permissions
from contextcore.tokens import ContextToken

__all__ = ["get_view_admin_token"]


def get_view_admin_token() -> ContextToken:
    """Return a fresh ContextToken for ContextView → Admin/Brain calls.

    Generates a new token with a 5-minute TTL on each call to prevent
    immortal tokens from being cached or leaked.

    Grants the minimal set of permissions needed by the View service:
    - brain:read       — read traces, agents, facts for dashboard rendering
    - trace:read       — trace detail views
    - admin:read       — health, metrics, service status
    """
    return ContextToken(
        token_id="view-admin-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.TRACE_READ,
            Permissions.ADMIN_READ,
        ),
        exp_unix=time.time() + 300,  # 5 minutes TTL
    )

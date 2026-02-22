"""View → Brain service token factory.

Provides a single-source ContextToken for all ContextView calls to Brain.

Usage::

    from contextunity.core.brain_token import get_brain_service_token

    token = get_brain_service_token()
    client = BrainClient(host=brain_host, mode="grpc", token=token)
"""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.tokens import mint_service_token

__all__ = ["get_brain_service_token"]

_PERMISSIONS = (
    Permissions.BRAIN_READ,
    Permissions.MEMORY_READ,
    Permissions.TRACE_READ,
)


def get_brain_service_token():
    """Return a cached ContextToken for View → Brain calls.

    Grants read-only permissions needed by the dashboard:
    - brain:read — traces, knowledge lookups
    - memory:read — episode stats, recent episodes

    Token has a 1-hour TTL (managed by ``mint_service_token``).
    """
    return mint_service_token("view-brain-service", permissions=_PERMISSIONS)

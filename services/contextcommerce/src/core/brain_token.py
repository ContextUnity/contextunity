"""Commerce → Brain service token factory.

Provides a single-source ContextToken for all Commerce service calls to Brain.

Usage::

    from core.brain_token import get_brain_service_token

    token = get_brain_service_token()
    client = BrainClient(host=brain_host, token=token)
"""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.tokens import mint_service_token

__all__ = ["get_brain_service_token"]

_PERMISSIONS = (
    Permissions.BRAIN_READ,
    Permissions.BRAIN_WRITE,
    Permissions.MEMORY_READ,
    Permissions.TRACE_WRITE,
)


def get_brain_service_token():
    """Return a cached ContextToken for Commerce → Brain calls.

    Grants the minimal set of permissions needed by Commerce:
    - brain:read / brain:write — taxonomy, product data, search
    - memory:read — entity memory lookups
    - trace:write — audit trail

    Token has a 1-hour TTL (managed by ``mint_service_token``).
    """
    return mint_service_token("commerce-brain-service", permissions=_PERMISSIONS)

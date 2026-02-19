"""Commerce → Brain service token factory.

Provides a single-source ContextToken for all Commerce service calls to Brain.

Usage::

    from core.brain_token import get_brain_service_token

    token = get_brain_service_token()
    client = BrainClient(host=brain_host, token=token)
"""

from __future__ import annotations

from functools import lru_cache

from contextcore.permissions import Permissions
from contextcore.tokens import ContextToken

__all__ = ["get_brain_service_token"]


@lru_cache(maxsize=1)
def get_brain_service_token() -> ContextToken:
    """Return a cached ContextToken for Commerce → Brain calls.

    Grants the minimal set of permissions needed by Commerce:
    - brain:read / brain:write — taxonomy, product data, search
    - memory:read — entity memory lookups
    - trace:write — audit trail
    """
    return ContextToken(
        token_id="commerce-brain-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.BRAIN_WRITE,
            Permissions.MEMORY_READ,
            Permissions.TRACE_WRITE,
        ),
    )

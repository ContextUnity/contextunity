"""View → Brain service token factory.

Provides a single-source ContextToken for all ContextView calls to Brain.

Usage::

    from contextunity.core.brain_token import get_brain_service_token

    token = get_brain_service_token()
    client = BrainClient(host=brain_host, mode="grpc", token=token)
"""

from __future__ import annotations

from functools import lru_cache

from contextcore.permissions import Permissions
from contextcore.tokens import ContextToken

__all__ = ["get_brain_service_token"]


@lru_cache(maxsize=1)
def get_brain_service_token() -> ContextToken:
    """Return a cached ContextToken for View → Brain calls.

    Grants read-only permissions needed by the dashboard:
    - brain:read — traces, knowledge lookups
    - memory:read — episode stats, recent episodes
    """
    return ContextToken(
        token_id="view-brain-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.MEMORY_READ,
            Permissions.TRACE_READ,
        ),
    )

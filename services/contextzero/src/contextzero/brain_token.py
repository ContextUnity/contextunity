"""Zero → Brain service token factory.

Provides a single-source ContextToken for all ContextZero calls to Brain.
"""

from __future__ import annotations

from functools import lru_cache

from contextcore.permissions import Permissions
from contextcore.tokens import ContextToken

__all__ = ["get_brain_service_token"]


@lru_cache(maxsize=1)
def get_brain_service_token() -> ContextToken:
    """Return a cached ContextToken for Zero → Brain calls.

    Grants minimal permissions needed by Zero:
    - trace:write — privacy audit trail logging
    """
    return ContextToken(
        token_id="zero-brain-service",
        permissions=(Permissions.TRACE_WRITE,),
    )

"""Zero → Brain service token factory.

Provides a single-source ContextToken for all ContextZero calls to Brain.
"""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.tokens import mint_service_token

__all__ = ["get_brain_service_token"]


def get_brain_service_token():
    """Return a cached ContextToken for Zero → Brain calls.

    Grants minimal permissions needed by Zero:
    - trace:write — privacy audit trail logging

    Token has a 1-hour TTL (managed by ``mint_service_token``).
    """
    return mint_service_token(
        "zero-brain-service",
        permissions=(Permissions.TRACE_WRITE,),
    )

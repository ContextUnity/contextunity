"""Centralized service endpoint resolution for contextunity.view.

All service code must use get_brain_endpoint() instead of settings/os.getenv.
Endpoints are resolved once at first call (Django settings → Redis → default).
"""

from typing import Optional

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)

_brain_endpoint: Optional[str] = None


def get_brain_endpoint() -> str:
    """Get the resolved Brain endpoint (cached after first call).

    Resolution: CU_BRAIN_GRPC_URL (via Django settings) → Redis "brain" → localhost:50051
    """
    global _brain_endpoint
    if _brain_endpoint is not None:
        return _brain_endpoint

    from contextunity.core.discovery import resolve_service_endpoint
    from django.conf import settings

    configured = getattr(settings, "CU_BRAIN_GRPC_URL", "")

    _brain_endpoint = resolve_service_endpoint(
        "brain",
        configured_host=configured,
        default_host="localhost:50051",
    )

    logger.info("View service endpoints resolved: brain=%s", _brain_endpoint)
    return _brain_endpoint


__all__ = ["get_brain_endpoint"]

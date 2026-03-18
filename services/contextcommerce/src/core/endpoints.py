"""Centralized service endpoint resolution for ContextCommerce.

All service code must use get_brain_endpoint()
instead of os.getenv() or settings.
Endpoints are resolved once at first call (settings → env → Redis auto-discovery → default).
"""

from typing import Optional

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)

# Cached resolved endpoint
_brain_endpoint: Optional[str] = None


def get_brain_endpoint() -> str:
    """Get the resolved Brain endpoint.

    Resolution order (once, cached):
    1. CONTEXTBRAIN_GRPC_URL from Django settings
    2. Redis auto-discovery for service_type="brain"
    3. Default: localhost:50051
    """
    global _brain_endpoint
    if _brain_endpoint is not None:
        return _brain_endpoint

    from contextcore.discovery import resolve_service_endpoint

    # Try Django settings first
    configured = ""
    try:
        from django.conf import settings

        configured = getattr(settings, "CONTEXTBRAIN_GRPC_URL", "")
    except Exception:
        pass

    _brain_endpoint = resolve_service_endpoint(
        "brain",
        configured_host=configured,
        default_host="localhost:50051",
    )

    logger.info("Commerce brain endpoint resolved: %s", _brain_endpoint)
    return _brain_endpoint


__all__ = ["get_brain_endpoint"]

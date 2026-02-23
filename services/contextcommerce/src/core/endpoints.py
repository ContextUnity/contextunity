"""Centralized service endpoint resolution for ContextCommerce.

All service code must use get_brain_endpoint() / get_temporal_url()
instead of os.getenv() or settings.
Endpoints are resolved once at first call (env → Redis auto-discovery → default).
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

# Cached resolved endpoints
_brain_endpoint: Optional[str] = None
_temporal_url: Optional[str] = None


def get_brain_endpoint() -> str:
    """Get the resolved Brain endpoint.

    Resolution order (once, cached):
    1. CONTEXT_BRAIN_URL env var (or Django settings)
    2. Redis auto-discovery for service_type="brain"
    3. Default: localhost:50051
    """
    global _brain_endpoint
    if _brain_endpoint is not None:
        return _brain_endpoint

    from contextcore.discovery import resolve_service_endpoint

    # Try Django settings first, fall back to env var
    configured = ""
    try:
        from django.conf import settings

        configured = getattr(settings, "CONTEXT_BRAIN_URL", "")
    except Exception:
        configured = os.getenv("CONTEXT_BRAIN_URL", "")

    _brain_endpoint = resolve_service_endpoint(
        "brain",
        configured_host=configured,
        default_host="localhost:50051",
    )

    logger.info("Commerce brain endpoint resolved: %s", _brain_endpoint)
    return _brain_endpoint


def get_temporal_url() -> str:
    """Get Temporal server URL (cached after first call).

    Resolution: TEMPORAL_URL env var → default localhost:7233.
    Temporal doesn't use Redis discovery — it's infrastructure, not a ContextUnity service.
    """
    global _temporal_url
    if _temporal_url is not None:
        return _temporal_url

    _temporal_url = os.getenv("TEMPORAL_URL", "localhost:7233")
    logger.info("Commerce temporal endpoint resolved: %s", _temporal_url)
    return _temporal_url


__all__ = ["get_brain_endpoint", "get_temporal_url"]

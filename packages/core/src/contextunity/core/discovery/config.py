"""Shared configuration helpers for service discovery."""

from __future__ import annotations

from ..config import get_core_config
from ..logging import get_contextunit_logger

logger = get_contextunit_logger(__name__)

# Default prefix for all service discovery keys in Redis
DEFAULT_PREFIX = "contextunity:services"
DEFAULT_TTL = 30  # seconds
STREAM_SECRET_TTL = 3600  # seconds

# Project registry prefix
PROJECTS_PREFIX = "contextunity:projects"


def _get_prefix() -> str:
    """Get service discovery key prefix from shared config."""
    config = get_core_config()
    return getattr(config, "service_discovery_prefix", None) or DEFAULT_PREFIX


def _get_ttl() -> int:
    """Get service discovery TTL from shared config."""
    config = get_core_config()
    ttl = getattr(config, "service_discovery_ttl", None)
    return int(ttl) if ttl else DEFAULT_TTL


def _get_redis_url(redis_url: str | None) -> str | None:
    """Resolve Redis URL from explicit arg or shared config.

    Returns None when Redis is not configured. The model-level
    ``model_post_init`` already clears ``redis.url`` when
    ``redis.enabled`` is False, so checking the URL is sufficient.
    """
    if redis_url:
        return redis_url
    return get_core_config().redis.url or None


def _redis_key(service: str, instance: str) -> str:
    return f"{_get_prefix()}:{service}:{instance}"


def _project_key(project_id: str) -> str:
    return f"{PROJECTS_PREFIX}:{project_id}"

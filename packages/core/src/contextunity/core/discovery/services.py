"""Service registration, heartbeat, and discovery via Redis.

Used by:
- Services: register themselves on startup (``register_service()``)
- contextunity.view: discover all running instances (``discover_services()``)
- Projects: discover tenant-scoped services via ``discover_services(tenant_id=...)``
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from ..exceptions import RedisConnectionError
from ..logging import get_contextunit_logger
from .client import RedisNotAvailable, SyncRedisClient
from .config import _get_prefix, _get_redis_url, _get_ttl, _redis_key

logger = get_contextunit_logger(__name__)


@dataclass
class ServiceInfo:
    """Information about a running service instance."""

    service: str  # e.g. "brain", "router", "worker"
    instance: str  # e.g. "shared", "nszu", "default"
    endpoint: str  # e.g. "localhost:50051"
    tenants: list[str] = field(default_factory=list)  # e.g. ["traverse", "pinkpony"] or [] = all
    metadata: dict[str, Any] = field(default_factory=dict)  # optional extra info

    def serves_tenant(self, tenant_id: str) -> bool:
        """Check if this service instance serves the given tenant.

        An empty tenants list indicates that the service is shared and serves
        all tenants.

        Args:
            tenant_id: The unique identifier of the tenant.

        Returns:
            bool: True if the tenant is served, False otherwise.
        """
        return not self.tenants or tenant_id in self.tenants


# ── Registration (called by services on startup) ────────────────────


async def register_service(
    service: str,
    instance: str,
    endpoint: str,
    redis_url: str | None = None,
    tenants: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> asyncio.Task[None] | None:
    """Register a service instance in Redis and start the heartbeat loop.

    Args:
        service: Service type (e.g., "brain", "router", "worker").
        instance: Unique name for this instance (e.g., "shared", "nszu").
        endpoint: gRPC server endpoint string (e.g., "localhost:50051").
        redis_url: Optional Redis URL connection string.
        tenants: List of tenant IDs this instance serves. An empty list or None
            indicates a shared instance serving all tenants.
        metadata: Optional metadata dictionary associated with the instance.

    Returns:
        asyncio.Task[None] | None: The background heartbeat task, or None if
        Redis is unavailable or connection fails.
    """
    try:
        import redis.asyncio as aioredis
    except ImportError:
        logger.warning(
            "Service registration DISABLED: 'redis' package not installed in this venv. "
            "Install it via the [redis] extra: uv pip install 'context%s[redis]'",
            service,
        )
        return None

    url = _get_redis_url(redis_url)
    if not url:
        logger.warning(
            "Service registration DISABLED: REDIS_URL is not set. Service '%s/%s' will NOT appear in the service mesh.",
            service,
            instance,
        )
        return None

    key = _redis_key(service, instance)
    value = json.dumps(
        {
            "endpoint": endpoint,
            "service": service,
            "instance": instance,
            "tenants": tenants or [],
            **(metadata or {}),
        }
    )
    ttl = _get_ttl()

    async def _heartbeat():
        """Periodically refresh the key to signal liveness."""
        r = aioredis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        try:
            while True:
                try:
                    await r.setex(key, ttl, value)
                    logger.debug("Heartbeat: %s -> %s (TTL=%ds)", key, endpoint, ttl)
                except Exception as e:
                    logger.warning(
                        "Service '%s/%s' heartbeat failed: %s", service, instance, RedisConnectionError(e, url)
                    )
                # Sleep for half the TTL to ensure overlap
                await asyncio.sleep(ttl // 2 or 10)
        except asyncio.CancelledError:
            # Deregister on shutdown
            try:
                await r.delete(key)
                logger.info("Deregistered service: %s", key)
            except Exception as e:
                logger.debug("Failed to deregister service %s: %s", key, e)
            raise
        finally:
            await r.aclose()

    # Validate connectivity before starting heartbeat — fail loudly, not silently
    probe = aioredis.from_url(url, decode_responses=True, socket_connect_timeout=5)
    try:
        ping_result = probe.ping()
        if asyncio.iscoroutine(ping_result):
            await ping_result
    except Exception as e:
        await probe.aclose()
        err = RedisConnectionError(e, url)
        logger.error("Service registration FAILED for %s/%s: %s", service, instance, err)
        raise err from e
    finally:
        await probe.aclose()

    task = asyncio.create_task(_heartbeat())
    logger.info("Service registered: %s/%s at %s (tenants=%s)", service, instance, endpoint, tenants or "all")
    return task


async def deregister_service(
    service: str,
    instance: str,
    redis_url: str | None = None,
) -> None:
    """Explicitly deregister a service instance.

    Args:
        service: Service type of the instance.
        instance: Name of the instance to deregister.
        redis_url: Optional Redis URL connection string.
    """
    try:
        import redis.asyncio as aioredis
    except ImportError:
        return

    url = _get_redis_url(redis_url)
    if not url:
        return

    key = _redis_key(service, instance)
    r = aioredis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    try:
        await r.delete(key)
        logger.info("Deregistered service: %s", key)
    except Exception as e:
        logger.warning("Service '%s/%s' deregistration failed: %s", service, instance, RedisConnectionError(e, url))
    finally:
        await r.aclose()


# ── Discovery (called by contextunity.view or other services) ─────────────


def discover_services(
    service_type: str | None = None,
    tenant_id: str | None = None,
    redis_url: str | None = None,
) -> list[ServiceInfo]:
    """Discover running service instances matching criteria from Redis.

    Args:
        service_type: Service type to filter by (e.g., "brain", "router"). If None,
            returns instances of all service types.
        tenant_id: Optional tenant filter. Only services serving this tenant are returned.
            If None, returns all service instances.
        redis_url: Optional Redis URL connection string.

    Returns:
        list[ServiceInfo]: A list of ServiceInfo objects for discovered instances.
    """
    url = _get_redis_url(redis_url)
    if not url:
        logger.debug("Service discovery: Redis not configured, skipping.")
        return []

    prefix = _get_prefix()
    pattern = f"{prefix}:{service_type}:*" if service_type else f"{prefix}:*"

    services: list[ServiceInfo] = []
    try:
        r = SyncRedisClient(url)
        keys = r.keys(pattern)
        for key in keys:
            raw = r.get(key)
            if not raw:
                continue
            try:
                data = json.loads(raw)
                info = ServiceInfo(
                    service=data.get("service", "unknown"),
                    instance=data.get("instance", "unknown"),
                    endpoint=data.get("endpoint", ""),
                    tenants=data.get("tenants", []),
                    metadata={k: v for k, v in data.items() if k not in ("service", "instance", "endpoint", "tenants")},
                )
                # Apply tenant filter if specified
                if tenant_id and not info.serves_tenant(tenant_id):
                    continue
                services.append(info)
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning("Invalid service discovery data for %s: %s", key, e)
        r.close()
    except RedisNotAvailable:
        logger.warning("Service discovery DISABLED: 'redis' package not installed in this venv.")
    except Exception as e:
        logger.warning("Service discovery for '%s' failed: %s", service_type or "all", RedisConnectionError(e, url))

    return services


def discover_endpoints(
    service_type: str,
    tenant_id: str | None = None,
    redis_url: str | None = None,
) -> dict[str, str]:
    """Discover endpoints for a service type, returning a mapping of instance names to endpoints.

    Args:
        service_type: Service type to discover (e.g., "brain", "router").
        tenant_id: Optional tenant filter to restrict discovered endpoints.
        redis_url: Optional Redis URL connection string.

    Returns:
        dict[str, str]: A dictionary mapping instance name to endpoint.
    """
    return {
        s.instance: s.endpoint
        for s in discover_services(
            service_type=service_type,
            tenant_id=tenant_id,
            redis_url=redis_url,
        )
    }

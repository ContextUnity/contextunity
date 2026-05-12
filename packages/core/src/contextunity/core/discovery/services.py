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
        """Check if this service instance serves a given tenant.

        Empty tenants list means the service is shared (serves all tenants).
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
    """Register a service instance in Redis and start heartbeat.

    Args:
        service: Service type ("brain", "router", "worker", "commerce", "view")
        instance: Instance name ("shared", "nszu", "default")
        endpoint: gRPC endpoint ("localhost:50051")
        redis_url: Redis URL (defaults to REDIS_URL env var)
        tenants: List of tenant IDs this instance serves.
                 Empty list or None = shared instance (serves all tenants).
                 Example: ["traverse", "pinkpony"] or ["nszu"]
        metadata: Optional metadata dict (port, version, etc.)

    Returns:
        Background heartbeat task, or None if Redis is unavailable.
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
    """Explicitly deregister a service instance."""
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
    """Discover running service instances from Redis (synchronous).

    Args:
        service_type: Filter by service type ("brain", "router", etc.)
                      If None, returns all services.
        tenant_id: Filter by tenant scope. If set, only returns services that
                   serve this tenant (or shared services with empty tenants list).
                   If None, returns ALL services (admin mode for contextunity.view).
        redis_url: Redis URL (defaults to REDIS_URL env var)

    Returns:
        List of ServiceInfo for discovered instances.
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
    """Discover endpoints for a service type as {instance_name: endpoint} dict.

    Args:
        service_type: Service type to discover ("brain", "router", etc.)
        tenant_id: If set, only returns services scoped to this tenant.
                   None = return all (admin mode).
        redis_url: Redis URL override.

    Returns:
        Dict mapping instance name to endpoint.
    """
    return {
        s.instance: s.endpoint
        for s in discover_services(
            service_type=service_type,
            tenant_id=tenant_id,
            redis_url=redis_url,
        )
    }

"""Service discovery for ContextUnity services.

Provides registration (heartbeat) and discovery of running service instances
via Redis. Used by:
- Services: register themselves on startup (call `register_service()` in server main)
- ContextView: discover all running instances (call `discover_services()`) — admin, no tenant filter
- Projects: discover only their tenant-scoped services via `discover_services(tenant_id=...)`

All discovery uses the SAME shared Redis that services already connect to.
ContextView knows Redis via REDIS_URL in settings.py — same Redis as Brain/Router/Worker.

Redis dependency is OPTIONAL — if redis is not installed, registration/discovery
are no-ops (graceful degradation).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# Default prefix for all service discovery keys in Redis
DEFAULT_PREFIX = "contextunity:services"
DEFAULT_TTL = 30  # seconds


@dataclass
class ServiceInfo:
    """Information about a running service instance."""

    service: str  # e.g. "brain", "router", "worker"
    instance: str  # e.g. "shared", "nszu", "default"
    endpoint: str  # e.g. "localhost:50051"
    tenants: list[str] = field(
        default_factory=list
    )  # e.g. ["traverse", "pinkpony"] or [] = all
    metadata: dict = field(default_factory=dict)  # optional extra info

    def serves_tenant(self, tenant_id: str) -> bool:
        """Check if this service instance serves a given tenant.

        Empty tenants list means the service is shared (serves all tenants).
        """
        return not self.tenants or tenant_id in self.tenants


def _get_prefix() -> str:
    return os.getenv("SERVICE_DISCOVERY_PREFIX", DEFAULT_PREFIX)


def _get_ttl() -> int:
    try:
        return int(os.getenv("SERVICE_DISCOVERY_TTL", str(DEFAULT_TTL)))
    except ValueError:
        return DEFAULT_TTL


def _redis_key(service: str, instance: str) -> str:
    return f"{_get_prefix()}:{service}:{instance}"


# ── Registration (called by services on startup) ────────────────────


async def register_service(
    service: str,
    instance: str,
    endpoint: str,
    redis_url: Optional[str] = None,
    tenants: Optional[list[str]] = None,
    metadata: Optional[dict] = None,
) -> Optional[asyncio.Task]:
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
        logger.debug("redis not installed — service discovery registration skipped")
        return None

    url = redis_url or os.getenv("REDIS_URL")
    if not url:
        logger.debug("REDIS_URL not set — service discovery registration skipped")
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
        r = aioredis.from_url(url, decode_responses=True)
        try:
            while True:
                try:
                    await r.setex(key, ttl, value)
                    logger.debug(f"Heartbeat: {key} -> {endpoint} (TTL={ttl}s)")
                except Exception as e:
                    logger.warning(f"Service discovery heartbeat failed: {e}")
                # Sleep for half the TTL to ensure overlap
                await asyncio.sleep(ttl // 2 or 10)
        except asyncio.CancelledError:
            # Deregister on shutdown
            try:
                await r.delete(key)
                logger.info(f"Deregistered service: {key}")
            except Exception:
                pass
            raise
        finally:
            await r.aclose()

    task = asyncio.create_task(_heartbeat())
    logger.info(
        f"Service registered: {service}/{instance} at {endpoint} (tenants={tenants or 'all'})"
    )
    return task


async def deregister_service(
    service: str,
    instance: str,
    redis_url: Optional[str] = None,
) -> None:
    """Explicitly deregister a service instance."""
    try:
        import redis.asyncio as aioredis
    except ImportError:
        return

    url = redis_url or os.getenv("REDIS_URL")
    if not url:
        return

    key = _redis_key(service, instance)
    r = aioredis.from_url(url, decode_responses=True)
    try:
        await r.delete(key)
        logger.info(f"Deregistered service: {key}")
    except Exception as e:
        logger.warning(f"Service deregistration failed: {e}")
    finally:
        await r.aclose()


# ── Discovery (called by ContextView or other services) ─────────────


def discover_services(
    service_type: Optional[str] = None,
    tenant_id: Optional[str] = None,
    redis_url: Optional[str] = None,
) -> list[ServiceInfo]:
    """Discover running service instances from Redis (synchronous).

    Args:
        service_type: Filter by service type ("brain", "router", etc.)
                      If None, returns all services.
        tenant_id: Filter by tenant scope. If set, only returns services that
                   serve this tenant (or shared services with empty tenants list).
                   If None, returns ALL services (admin mode for ContextView).
        redis_url: Redis URL (defaults to REDIS_URL env var)

    Returns:
        List of ServiceInfo for discovered instances.
    """
    try:
        import redis as redis_sync
    except ImportError:
        logger.debug("redis not installed — service discovery unavailable")
        return []

    url = redis_url or os.getenv("REDIS_URL")
    if not url:
        return []

    prefix = _get_prefix()
    pattern = f"{prefix}:{service_type}:*" if service_type else f"{prefix}:*"

    services: list[ServiceInfo] = []
    try:
        r = redis_sync.from_url(url, decode_responses=True)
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
                    metadata={
                        k: v
                        for k, v in data.items()
                        if k not in ("service", "instance", "endpoint", "tenants")
                    },
                )
                # Apply tenant filter if specified
                if tenant_id and not info.serves_tenant(tenant_id):
                    continue
                services.append(info)
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning(f"Invalid service discovery data for {key}: {e}")
        r.close()
    except Exception as e:
        logger.warning(f"Service discovery failed: {e}")

    return services


def discover_endpoints(
    service_type: str,
    tenant_id: Optional[str] = None,
    redis_url: Optional[str] = None,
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


__all__ = [
    "ServiceInfo",
    "register_service",
    "deregister_service",
    "discover_services",
    "discover_endpoints",
]

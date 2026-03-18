"""Celery tasks for ContextView cache synchronization."""

import json
from typing import Any, Dict

import redis.asyncio as redis
from celery import shared_task
from contextcore import get_context_unit_logger
from django.conf import settings

from contextunity.api.admin_client import AdminClient
from contextunity.api.admin_token import get_view_admin_token

logger = get_context_unit_logger(__name__)


@shared_task
def sync_service_health_to_cache():
    """Sync service health to Redis cache."""
    try:
        import asyncio

        async def _sync():
            admin = AdminClient(
                endpoint=getattr(settings, "CONTEXT_UNITY_URL", "unity.contextunity.ts.net:50056"),
                mode="grpc",
                token=get_view_admin_token(),
            )
            response = await admin.get_service_health()
            health_data = response.payload if hasattr(response, "payload") else {}

            # Reuse the same Redis instance as Brain (REDIS_URL)
            redis_url = getattr(settings, "REDIS_URL", settings.CELERY_BROKER_URL)
            redis_client = redis.from_url(
                redis_url,
                decode_responses=True,
            )
            # Key prefix to isolate from Brain/Router keys
            await redis_client.setex(
                "contextview:cache:service_health",
                60,  # TTL
                json.dumps(health_data),
            )
            await redis_client.close()

        asyncio.run(_sync())
        logger.info("Service health synced to cache")

    except Exception as e:
        logger.error(f"Failed to sync service health: {e}", exc_info=True)


@shared_task
def sync_memory_stats_to_cache():
    """Sync memory stats to Redis cache."""
    try:
        import asyncio

        async def _sync():
            admin = AdminClient(
                endpoint=getattr(settings, "CONTEXT_UNITY_URL", "unity.contextunity.ts.net:50056"),
                mode="grpc",
                token=get_view_admin_token(),
            )
            response = await admin.get_memory_stats()
            stats_data = response.payload if hasattr(response, "payload") else {}

            # Reuse the same Redis instance as Brain (REDIS_URL)
            redis_url = getattr(settings, "REDIS_URL", settings.CELERY_BROKER_URL)
            redis_client = redis.from_url(
                redis_url,
                decode_responses=True,
            )
            # Key prefix to isolate from Brain/Router keys
            await redis_client.setex(
                "contextview:cache:memory_stats",
                60,  # TTL
                json.dumps(stats_data),
            )
            await redis_client.close()

        asyncio.run(_sync())
        logger.info("Memory stats synced to cache")

    except Exception as e:
        logger.error(f"Failed to sync memory stats: {e}", exc_info=True)


async def get_service_health_from_cache() -> Dict[str, Any]:
    """Get service health from Redis cache (shared with Brain)."""
    try:
        redis_url = getattr(settings, "REDIS_URL", settings.CELERY_BROKER_URL)
        redis_client = redis.from_url(
            redis_url,
            decode_responses=True,
        )
        cached = await redis_client.get("contextview:cache:service_health")
        await redis_client.close()

        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.warning(f"Failed to get service health from cache: {e}")

    return {}


async def get_memory_stats_from_cache() -> Dict[str, Any]:
    """Get memory stats from Redis cache (shared with Brain)."""
    try:
        redis_url = getattr(settings, "REDIS_URL", settings.CELERY_BROKER_URL)
        redis_client = redis.from_url(
            redis_url,
            decode_responses=True,
        )
        cached = await redis_client.get("contextview:cache:memory_stats")
        await redis_client.close()

        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.warning(f"Failed to get memory stats from cache: {e}")

    return {}

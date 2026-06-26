import argparse
import asyncio
import sys
from collections.abc import AsyncIterator, Awaitable
from typing import Protocol

import redis.asyncio as aioredis
from contextunity.core import get_contextunit_logger

from contextunity.router.core import get_core_config

logger = get_contextunit_logger("clean_registrations")

_REDIS_PREFIX = "router:registrations"


class _RegistrationCleanerRedis(Protocol):
    def scan_iter(self, match: str) -> AsyncIterator[str | bytes]: ...
    def delete(self, *names: str) -> Awaitable[object]: ...
    def aclose(self) -> Awaitable[object]: ...


async def _scan_keys(client: _RegistrationCleanerRedis, pattern: str) -> list[str]:
    keys: list[str] = []
    async for raw_key in client.scan_iter(pattern):
        key = raw_key.decode() if isinstance(raw_key, bytes) else raw_key
        keys.append(key)
    return keys


async def main():
    parser = argparse.ArgumentParser(description="Clean registered graphs from Redis.")
    parser.add_argument(
        "project_id",
        nargs="?",
        default="all",
        help="The project ID to delete (e.g. 'nszu'). Defaults to 'all', which will clear all registrations.",
    )

    args = parser.parse_args()
    config = get_core_config()

    try:
        r: _RegistrationCleanerRedis = aioredis.from_url(
            config.redis.url,
            decode_responses=True,
        )
    except Exception as e:
        logger.error("Failed to connect to Redis: %s", e)
        sys.exit(1)

    try:
        if args.project_id == "all":
            logger.info("Finding all registrations...")
            keys = await _scan_keys(r, f"{_REDIS_PREFIX}:*")
            if not keys:
                logger.info("No registrations found.")
            else:
                raw_count = await r.delete(*keys)
                count = raw_count if isinstance(raw_count, int) else int(str(raw_count))
                logger.info("Deleted %s registration keys.", count)
        else:
            keys = [
                f"{_REDIS_PREFIX}:{args.project_id}",
                f"{_REDIS_PREFIX}:{args.project_id}:hash",
            ]
            raw_count = await r.delete(*keys)
            count = raw_count if isinstance(raw_count, int) else int(str(raw_count))
            if count > 0:
                logger.info("Deleted %s keys for project '%s'.", count, args.project_id)
            else:
                logger.warning("No keys found for project '%s'.", args.project_id)
    finally:
        await r.aclose()


if __name__ == "__main__":
    asyncio.run(main())

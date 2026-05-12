from typing import Any, Optional

import redis.asyncio as redis
from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


class RedisProvider:
    """Redis provider for AI Gateway shared state.
    Used for token revocation, rate limiting, and LangGraph checkpointers.

    Respects the platform-level ``redis.enabled`` flag from ``SharedConfig``.
    When Redis is disabled, all operations are graceful no-ops.
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: str | None = None,
        *,
        url: str | None = None,
    ):
        self._url = url
        self.host = host if url is None else ""
        self.port = port if url is None else 0
        self.db = db if url is None else 0
        self.password = password if url is None else None
        self._client: Optional[redis.Redis] = None

    @classmethod
    def from_url(cls, url: str) -> "RedisProvider":
        """Create a RedisProvider configured to connect via URL."""
        return cls(url=url)

    async def connect(self):
        if not self.host and not self._url:
            return
        if not self._client:
            if self._url:
                self._client = redis.Redis.from_url(self._url, decode_responses=True)
            else:
                self._client = redis.Redis(
                    host=self.host,
                    port=self.port,
                    db=self.db,
                    password=self.password,
                    decode_responses=True,
                )
            try:
                from typing import Awaitable, cast

                await cast(Awaitable[bool], self._client.ping())
                if self._url:
                    logger.info("Connected to Redis via URL")
                else:
                    logger.info("Connected to Redis at %s:%s", self.host, self.port)
            except Exception as e:
                logger.error("Failed to connect to Redis: %s", e)
                self._client = None

    def pipeline(self) -> Any:
        if not self._client:
            raise RuntimeError("Redis client not connected")
        return self._client.pipeline()

    async def get(self, key: str) -> Optional[str]:
        if not self._client:
            await self.connect()
        return await self._client.get(key) if self._client else None

    async def set(self, key: str, value: str, ex: Optional[int] = None):
        if not self._client:
            await self.connect()
        if self._client:
            await self._client.set(key, value, ex=ex)

    async def delete(self, key: str):
        if not self._client:
            await self.connect()
        if self._client:
            await self._client.delete(key)

    async def close(self):
        if self._client:
            await self._client.close()
            self._client = None

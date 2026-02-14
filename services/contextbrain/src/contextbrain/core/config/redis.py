"""Redis configuration for ContextBrain working memory."""

from pydantic import BaseModel, ConfigDict


class RedisConfig(BaseModel):
    """Redis configuration for working memory and caching.

    Brain owns the Redis layer — Router just calls Brain RPCs.
    """

    model_config = ConfigDict(extra="ignore")

    url: str = ""  # Set via BRAIN_REDIS_URL
    enabled: bool = False  # Auto-enabled when URL is set

    # Default TTLs
    working_memory_ttl: int = 3600  # 1 hour
    checkpoint_ttl: int = 86400  # 24 hours
    cache_ttl: int = 300  # 5 minutes

    # Connection pool
    pool_min_size: int = 1
    pool_max_size: int = 10
    socket_timeout: float = 5.0

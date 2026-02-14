"""BrainService - unified gRPC service using ContextUnit protocol.

Composed of modular handler mixins for different domains.
"""

from __future__ import annotations

import os

from contextcore import brain_pb2_grpc, get_context_unit_logger

from ..storage.duckdb_store import DuckDBStore
from ..storage.postgres import NewsStore, PostgresKnowledgeStore
from .embedders import get_embedder
from .handlers import (
    CommerceHandlersMixin,
    KnowledgeHandlersMixin,
    MemoryHandlersMixin,
    NewsHandlersMixin,
    TaxonomyHandlersMixin,
    TraceHandlersMixin,
    WorkingMemoryHandlersMixin,
)

logger = get_context_unit_logger(__name__)


class BrainService(
    KnowledgeHandlersMixin,
    MemoryHandlersMixin,
    TraceHandlersMixin,
    TaxonomyHandlersMixin,
    NewsHandlersMixin,
    CommerceHandlersMixin,
    WorkingMemoryHandlersMixin,
    brain_pb2_grpc.BrainServiceServicer,
):
    """Unified implementation of the Brain gRPC service using ContextUnit.

    Composed of modular handler mixins:
    - KnowledgeHandlersMixin: search, upsert, KG operations
    - MemoryHandlersMixin: episodes, facts
    - TraceHandlersMixin: agent execution traces
    - TaxonomyHandlersMixin: taxonomy CRUD
    - NewsHandlersMixin: news items and posts
    - CommerceHandlersMixin: verifications
    - WorkingMemoryHandlersMixin: Redis-backed working memory
    """

    def __init__(self):
        dsn = os.getenv("BRAIN_DATABASE_URL") or os.getenv("DATABASE_URL")
        if not dsn:
            raise RuntimeError(
                "BRAIN_DATABASE_URL or DATABASE_URL must be set. "
                "Example: postgresql://brain:brain_dev@localhost:5433/brain"
            )
        self.storage = PostgresKnowledgeStore(dsn=dsn)
        self.news_store = NewsStore(dsn=dsn)
        self.duckdb = DuckDBStore()
        self.embedder = get_embedder()

        # Optional Redis for working memory (Phase 2 of memory plan)
        self.redis_store = None
        self._init_redis()

    def _init_redis(self) -> None:
        """Initialize Redis store if BRAIN_REDIS_URL is configured."""
        from ..core import get_core_config

        config = get_core_config()
        if config.redis.enabled and config.redis.url:
            try:
                from ..storage.redis_store import BrainRedisStore

                self.redis_store = BrainRedisStore(
                    redis_url=config.redis.url,
                    default_ttl=config.redis.working_memory_ttl,
                )
                logger.info("Redis working memory enabled: %s", config.redis.url[:30] + "...")
            except Exception as e:
                logger.warning("Failed to initialize Redis store: %s", e)
                self.redis_store = None
        else:
            logger.info("Redis working memory disabled (no BRAIN_REDIS_URL)")


__all__ = ["BrainService"]

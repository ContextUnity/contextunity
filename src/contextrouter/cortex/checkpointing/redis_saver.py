"""Redis-based checkpoint saver for LangGraph.

Provides persistent state storage for dispatcher agent using Redis.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver, Checkpoint, CheckpointMetadata

from contextrouter.core import get_core_config
from contextrouter.modules.providers.redis import RedisProvider

logger = logging.getLogger(__name__)


class RedisCheckpointSaver(BaseCheckpointSaver):
    """Redis-based checkpoint saver for LangGraph state persistence.
    
    Stores checkpoint state in Redis with configurable TTL.
    Supports multi-instance deployments with shared state.
    """
    
    def __init__(
        self,
        redis: RedisProvider | None = None,
        key_prefix: str = "checkpoint:dispatcher:",
        default_ttl: int = 86400,  # 24 hours
    ):
        """Initialize Redis checkpoint saver.
        
        Args:
            redis: Redis provider instance (creates new if None)
            key_prefix: Prefix for Redis keys
            default_ttl: Default TTL in seconds for checkpoints
        """
        if redis is None:
            config = get_core_config()
            redis = RedisProvider(
                host=config.redis.host,
                port=config.redis.port,
                db=config.redis.db,
                password=config.redis.password,
            )
        
        self.redis = redis
        self.key_prefix = key_prefix
        self.default_ttl = default_ttl
    
    def _make_key(self, thread_id: str) -> str:
        """Create Redis key for checkpoint."""
        return f"{self.key_prefix}{thread_id}"
    
    async def put(
        self,
        config: dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: dict[str, Any] | None = None,
    ) -> None:
        """Save checkpoint to Redis.
        
        Args:
            config: LangGraph config with thread_id
            checkpoint: Checkpoint state to save
            metadata: Checkpoint metadata
            new_versions: Optional version information
        """
        thread_id = config.get("configurable", {}).get("thread_id")
        if not thread_id:
            logger.warning("No thread_id in config, skipping checkpoint save")
            return
        
        key = self._make_key(thread_id)
        
        # Serialize checkpoint
        checkpoint_data = {
            "checkpoint": checkpoint,
            "metadata": metadata,
            "new_versions": new_versions,
        }
        
        try:
            data_str = json.dumps(checkpoint_data, default=str)
            await self.redis.set(key, data_str, ex=self.default_ttl)
            logger.debug(f"Saved checkpoint for thread_id: {thread_id}")
        except Exception as e:
            logger.error(f"Failed to save checkpoint for {thread_id}: {e}")
            # Don't raise - checkpointing is best-effort
    
    async def get(
        self,
        config: dict[str, Any],
    ) -> Checkpoint | None:
        """Get checkpoint from Redis.
        
        Args:
            config: LangGraph config with thread_id
            
        Returns:
            Checkpoint if found, None otherwise
        """
        thread_id = config.get("configurable", {}).get("thread_id")
        if not thread_id:
            return None
        
        key = self._make_key(thread_id)
        
        try:
            data_str = await self.redis.get(key)
            if not data_str:
                return None
            
            checkpoint_data = json.loads(data_str)
            logger.debug(f"Retrieved checkpoint for thread_id: {thread_id}")
            return checkpoint_data.get("checkpoint")
        except Exception as e:
            logger.error(f"Failed to get checkpoint for {thread_id}: {e}")
            return None
    
    async def list(
        self,
        config: dict[str, Any],
        filter: dict[str, Any] | None = None,
        before: str | None = None,
        limit: int | None = None,
    ) -> list[Checkpoint]:
        """List checkpoints (not fully implemented for Redis).
        
        Note: Redis doesn't have native list operations for this pattern.
        This would require scanning keys, which is expensive.
        
        Args:
            config: LangGraph config
            filter: Optional filter criteria
            before: Optional timestamp filter
            limit: Optional limit
            
        Returns:
            List of checkpoints (empty for now)
        """
        # Redis doesn't support efficient listing of checkpoints
        # Would require SCAN operation which is expensive
        logger.debug("List checkpoints not fully implemented for Redis")
        return []
    
    async def delete(self, config: dict[str, Any]) -> None:
        """Delete checkpoint from Redis.
        
        Args:
            config: LangGraph config with thread_id
        """
        thread_id = config.get("configurable", {}).get("thread_id")
        if not thread_id:
            return
        
        key = self._make_key(thread_id)
        
        try:
            await self.redis.delete(key)
            logger.debug(f"Deleted checkpoint for thread_id: {thread_id}")
        except Exception as e:
            logger.error(f"Failed to delete checkpoint for {thread_id}: {e}")


__all__ = ["RedisCheckpointSaver"]

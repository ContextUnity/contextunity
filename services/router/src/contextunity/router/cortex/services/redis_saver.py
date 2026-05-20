"""Redis-based checkpoint saver for LangGraph.
Provides persistent state storage for dispatcher agent using Redis.
Implements the current LangGraph checkpoint API (aget_tuple/aput/alist/aput_writes).
IMPORTANT: Uses LangGraph's JsonPlusSerializer (via self.serde) for message
round-tripping. Plain json.dumps(default=str) MUST NOT be used — it destroys
BaseMessage objects by calling str() on them, which produces repr strings like
``content='...' additional_kwargs={}``. On the next read-back, this repr
becomes the new `.content`, causing recursive nesting.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator, Sequence

from contextunity.core import get_contextunit_logger
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)

from contextunity.router.core import get_core_config
from contextunity.router.modules.providers.redis import RedisProvider

logger = get_contextunit_logger(__name__)


class RedisCheckpointSaver(BaseCheckpointSaver[str]):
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
        """Initialize the Redis checkpoint saver.

        Args:
            redis: Optional pre-configured RedisProvider. If None, one is created
                from the platform config.
            key_prefix: Prefix prepended to all Redis keys for namespace isolation.
            default_ttl: Default expiration in seconds for stored checkpoints (24h default).
        """
        super().__init__()
        if redis is None:
            config = get_core_config()
            if config.redis.enabled and config.redis.url:
                redis = RedisProvider.from_url(config.redis.url)
            else:
                redis = RedisProvider(host="")  # no-op provider

        self.redis = redis
        self.key_prefix = key_prefix
        self.default_ttl = default_ttl

    # ── key helpers ──────────────────────────────────────────

    def _make_key(self, thread_id: str, checkpoint_ns: str = "") -> str:
        """Build the Redis key for a thread's latest checkpoint.

        Args:
            thread_id: The LangGraph thread identifier.
            checkpoint_ns: Optional namespace for sub-graph isolation.

        Returns:
            A prefixed Redis key string.
        """
        ns = checkpoint_ns or "default"
        return f"{self.key_prefix}{thread_id}:{ns}"

    def _writes_key(self, thread_id: str, checkpoint_ns: str, checkpoint_id: str) -> str:
        """Build the Redis key for pending writes linked to a specific checkpoint.

        Args:
            thread_id: The LangGraph thread identifier.
            checkpoint_ns: Namespace for sub-graph isolation.
            checkpoint_id: The specific checkpoint version identifier.

        Returns:
            A prefixed Redis key string for the writes hash.
        """
        ns = checkpoint_ns or "default"
        return f"{self.key_prefix}{thread_id}:{ns}:writes:{checkpoint_id}"

    @staticmethod
    def _thread_id(config: RunnableConfig) -> str:
        """Extract the thread ID from a RunnableConfig's configurable dict.

        Args:
            config: The LangGraph runnable configuration.

        Returns:
            The thread identifier, or an empty string if not set.
        """
        return config.get("configurable", {}).get("thread_id", "")

    @staticmethod
    def _checkpoint_ns(config: RunnableConfig) -> str:
        """Extract the checkpoint namespace from a RunnableConfig.

        Args:
            config: The LangGraph runnable configuration.

        Returns:
            The checkpoint namespace, or an empty string if not set.
        """
        return config.get("configurable", {}).get("checkpoint_ns", "")

    @staticmethod
    def _checkpoint_id(config: RunnableConfig) -> str | None:
        """Extract the checkpoint ID from a RunnableConfig, if present.

        Args:
            config: The LangGraph runnable configuration.

        Returns:
            The checkpoint identifier, or None if not set.
        """
        return config.get("configurable", {}).get("checkpoint_id")

    # ── serde helpers (proper message serialization) ─────────

    def _serialize(self, obj: Any) -> str:
        """Serialize an object using LangGraph's JsonPlusSerializer for lossless round-tripping.

        Args:
            obj: The Python object to serialize (dicts, BaseMessage, etc.).

        Returns:
            A JSON string envelope containing the type tag and encoded data.
        """
        type_tag, data = self.serde.dumps_typed(obj)
        # Store as a JSON envelope with type info for correct round-tripping
        envelope = json.dumps({"type": type_tag, "data": data.decode("latin-1")})
        return envelope

    def _deserialize(self, raw: bytes | str) -> Any:
        """Deserialize data stored by ``_serialize``, with legacy fallback.

        Tries the typed envelope format first, then falls back to plain JSON
        for backward compatibility during migration.

        Args:
            raw: The raw bytes or string from Redis.

        Returns:
            The deserialized Python object, or None if decoding fails.
        """
        if isinstance(raw, str):
            raw = raw.encode()

        # Try new envelope format first
        try:
            envelope = json.loads(raw)
            if isinstance(envelope, dict) and "type" in envelope and "data" in envelope:
                data_bytes = envelope["data"].encode("latin-1")
                return self.serde.loads_typed((envelope["type"], data_bytes))
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

        # Fallback: legacy plain JSON (migration period)
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass

        logger.warning("Could not deserialize checkpoint data, returning None")
        return None

    # ── required async API ──────────────────────────────────

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        """Fetch the latest checkpoint tuple for a thread from Redis.

        Args:
            config: RunnableConfig containing the thread_id and optional checkpoint_ns.

        Returns:
            A CheckpointTuple with state, metadata, and pending writes, or None if
            no checkpoint exists.
        """
        thread_id = self._thread_id(config)
        if not thread_id:
            return None

        checkpoint_ns = self._checkpoint_ns(config)
        key = self._make_key(thread_id, checkpoint_ns)

        try:
            data_raw = await self.redis.get(key)
            if not data_raw:
                return None

            data = self._deserialize(data_raw)
            if not data or not isinstance(data, dict):
                return None

            checkpoint = data["checkpoint"]
            metadata = data.get("metadata", {})
            parent_config = data.get("parent_config")

            # Reconstruct the config that produced this checkpoint
            stored_config: RunnableConfig = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint.get("id", ""),
                }
            }

            # Load pending writes
            pending_writes = None
            checkpoint_id = checkpoint.get("id", "")
            if checkpoint_id:
                writes_key = self._writes_key(thread_id, checkpoint_ns, checkpoint_id)
                writes_raw = await self.redis.get(writes_key)
                if writes_raw:
                    pending_writes = self._deserialize(writes_raw)

            return CheckpointTuple(
                config=stored_config,
                checkpoint=checkpoint,
                metadata=metadata,
                parent_config=parent_config,
                pending_writes=pending_writes,
            )
        except Exception as e:
            logger.error("Failed to get checkpoint for %s: %s", thread_id, e)
            return None

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """Persist a checkpoint to Redis with the configured TTL.

        Args:
            config: RunnableConfig identifying the target thread.
            checkpoint: The LangGraph checkpoint state to store.
            metadata: Additional metadata associated with this checkpoint.
            new_versions: Channel version map for incremental state tracking.

        Returns:
            An updated RunnableConfig pointing to the newly stored checkpoint.
        """
        thread_id = self._thread_id(config)
        if not thread_id:
            logger.warning("No thread_id in config, skipping checkpoint save")
            return config

        checkpoint_ns = self._checkpoint_ns(config)
        key = self._make_key(thread_id, checkpoint_ns)

        checkpoint_data = {
            "checkpoint": checkpoint,
            "metadata": metadata,
            "parent_config": {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": self._checkpoint_id(config),
                }
            },
        }

        try:
            data_str = self._serialize(checkpoint_data)
            await self.redis.set(key, data_str, ex=self.default_ttl)
            logger.debug("Saved checkpoint for thread_id: %s", thread_id)
        except Exception as e:
            logger.error("Failed to save checkpoint for %s: %s", thread_id, e)

        # Return updated config pointing to the new checkpoint
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint.get("id", ""),
            }
        }

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """Append intermediate channel writes to a checkpoint's pending writes in Redis.

        Args:
            config: RunnableConfig identifying the thread and checkpoint.
            writes: Sequence of (channel_name, value) tuples to persist.
            task_id: The task identifier that produced these writes.
            task_path: Optional task path for sub-graph context.
        """
        thread_id = self._thread_id(config)
        checkpoint_id = self._checkpoint_id(config) or ""
        checkpoint_ns = self._checkpoint_ns(config)

        if not thread_id or not checkpoint_id:
            return

        key = self._writes_key(thread_id, checkpoint_ns, checkpoint_id)

        try:
            # Append writes (load existing + extend)
            existing_raw = await self.redis.get(key)
            existing: list[object] = []
            if existing_raw:
                deserialized = self._deserialize(existing_raw)
                if isinstance(deserialized, list):
                    existing = deserialized

            for channel, value in writes:
                existing.append((task_id, channel, value))

            data_str = self._serialize(existing)
            await self.redis.set(key, data_str, ex=self.default_ttl)
        except Exception as e:
            logger.error("Failed to save writes for %s: %s", thread_id, e)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        """List available checkpoints. Returns only the current checkpoint (minimal implementation).

        Args:
            config: RunnableConfig identifying the thread, or None to skip.
            filter: Unused. Reserved for future metadata-based filtering.
            before: Unused. Reserved for future pagination.
            limit: Unused. Reserved for future result limiting.

        Yields:
            The current CheckpointTuple if one exists.
        """
        if config is None:
            return

        result = await self.aget_tuple(config)
        if result is not None:
            yield result


__all__ = ["RedisCheckpointSaver"]

"""Background service for always-active dispatcher agent."""

from __future__ import annotations

import logging
import threading
from typing import Any

from contextcore import ContextToken

from contextrouter.core import get_core_config
from contextrouter.cortex.graphs.dispatcher_agent import compile_dispatcher_graph

logger = logging.getLogger(__name__)

# Try to import checkpointing (optional)
try:
    from contextrouter.cortex.checkpointing.redis_saver import RedisCheckpointSaver

    CHECKPOINTING_AVAILABLE = True
except ImportError:
    CHECKPOINTING_AVAILABLE = False
    logger.debug("Checkpointing not available")

# Global dispatcher instance
_dispatcher_instance: "DispatcherService | None" = None
_dispatcher_lock = threading.Lock()


class DispatcherService:
    """Always-active dispatcher agent service.

    This service maintains a persistent graph instance and provides
    access to the dispatcher agent via API or Python import.
    """

    def __init__(self) -> None:
        """Initialize the dispatcher service."""
        self._graph = None
        self._initialized = False
        self._lock = threading.Lock()

    def _ensure_initialized(self) -> None:
        """Ensure the graph is compiled and ready."""
        if self._initialized and self._graph is not None:
            return

        with self._lock:
            if self._initialized and self._graph is not None:
                return

            logger.info("Initializing dispatcher agent graph...")

            # Try to enable checkpointing if available
            checkpointer = None
            if CHECKPOINTING_AVAILABLE:
                try:
                    config = get_core_config()
                    if config.redis.host:
                        redis = RedisCheckpointSaver()
                        checkpointer = redis
                        logger.info("Checkpointing enabled with Redis")
                except Exception as e:
                    logger.warning(f"Failed to initialize checkpointing: {e}")

            self._graph = compile_dispatcher_graph(checkpointer=checkpointer)
            self._initialized = True
            logger.info("Dispatcher agent graph initialized")

    @property
    def graph(self) -> Any:
        """Get the compiled graph instance."""
        self._ensure_initialized()
        return self._graph

    async def invoke(
        self,
        messages: list[dict[str, Any]],
        tenant_id: str = "default",
        session_id: str = "default",
        platform: str = "api",
        metadata: dict[str, Any] | None = None,
        max_iterations: int = 10,
        allowed_tools: list[str] | None = None,
        denied_tools: list[str] | None = None,
        trace_id: str | None = None,
        access_token: ContextToken | None = None,
    ) -> dict[str, Any]:
        """Invoke the dispatcher agent.

        Args:
            messages: List of messages (LangChain format)
            tenant_id: Tenant identifier for multi-tenant isolation
            session_id: Session identifier
            platform: Platform identifier (api, web, telegram, etc.)
            metadata: Additional metadata
            max_iterations: Maximum number of agent iterations
            allowed_tools: List of allowed tool names (empty = all allowed)
            denied_tools: List of denied tool names (blacklist)
            trace_id: Distributed trace ID (auto-generated if not provided)

        Returns:
            Final state from graph execution
        """
        import uuid

        self._ensure_initialized()

        # Generate trace_id if not provided
        if trace_id is None:
            trace_id = uuid.uuid4().hex

        state = {
            "messages": messages,
            "tenant_id": tenant_id,
            "session_id": session_id,
            "platform": platform,
            "metadata": metadata or {},
            "iteration": 0,
            "max_iterations": max_iterations,
            "allowed_tools": self._resolve_allowed_tools(allowed_tools, access_token),
            "denied_tools": denied_tools or [],
            "trace_id": trace_id,
            "access_token": access_token,
        }

        # Prefix thread_id with tenant for checkpointing isolation
        config = {"configurable": {"thread_id": f"{tenant_id}:{session_id}"}}

        result = await self._graph.ainvoke(state, config=config)
        return result

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tenant_id: str = "default",
        session_id: str = "default",
        platform: str = "api",
        metadata: dict[str, Any] | None = None,
        max_iterations: int = 10,
        allowed_tools: list[str] | None = None,
        denied_tools: list[str] | None = None,
        trace_id: str | None = None,
        access_token: ContextToken | None = None,
    ) -> Any:
        """Stream results from the dispatcher agent.

        Args:
            messages: List of messages (LangChain format)
            tenant_id: Tenant identifier for multi-tenant isolation
            session_id: Session identifier
            platform: Platform identifier
            metadata: Additional metadata
            max_iterations: Maximum number of agent iterations
            allowed_tools: List of allowed tool names (empty = all allowed)
            denied_tools: List of denied tool names (blacklist)

        Yields:
            Events from graph execution
        """
        self._ensure_initialized()

        import uuid

        # Generate trace_id if not provided
        if trace_id is None:
            trace_id = uuid.uuid4().hex

        state = {
            "messages": messages,
            "tenant_id": tenant_id,
            "session_id": session_id,
            "platform": platform,
            "metadata": metadata or {},
            "iteration": 0,
            "max_iterations": max_iterations,
            "allowed_tools": self._resolve_allowed_tools(allowed_tools, access_token),
            "denied_tools": denied_tools or [],
            "trace_id": trace_id,
            "access_token": access_token,
        }

        # Prefix thread_id with tenant for checkpointing isolation
        config = {"configurable": {"thread_id": f"{tenant_id}:{session_id}"}}

        async for event in self._graph.astream(state, config=config):
            yield event

    @staticmethod
    def _resolve_allowed_tools(
        explicit: list[str] | None,
        token: ContextToken | None,
    ) -> list[str]:
        """Merge explicit allowed_tools with token permissions.

        Priority: explicit list > token permissions > empty (all allowed).
        """
        if explicit:
            return explicit
        if token is not None and hasattr(token, "permissions") and token.permissions:
            try:
                from contextcore.permissions import extract_tool_names

                names = extract_tool_names(token.permissions)
                return sorted(names)  # deterministic ordering
            except ImportError:
                pass
        return []

    def reset(self) -> None:
        """Reset the graph (useful for testing or config reload)."""
        with self._lock:
            self._graph = None
            self._initialized = False
            logger.info("Dispatcher agent graph reset")


def get_dispatcher_service() -> DispatcherService:
    """Get or create the singleton dispatcher service.

    Returns:
        Singleton DispatcherService instance
    """
    global _dispatcher_instance

    if _dispatcher_instance is not None:
        return _dispatcher_instance

    with _dispatcher_lock:
        if _dispatcher_instance is not None:
            return _dispatcher_instance

        _dispatcher_instance = DispatcherService()
        logger.info("Dispatcher service singleton created")

    return _dispatcher_instance


def reset_dispatcher_service() -> None:
    """Reset the singleton (mainly for testing)."""
    global _dispatcher_instance
    with _dispatcher_lock:
        if _dispatcher_instance is not None:
            _dispatcher_instance.reset()
        _dispatcher_instance = None


__all__ = [
    "DispatcherService",
    "get_dispatcher_service",
    "reset_dispatcher_service",
]

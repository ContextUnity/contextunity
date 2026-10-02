"""Invocation and streaming runtime for the dispatcher service."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from contextunity.core import ContextToken
from langchain_core.messages import BaseMessage
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.cortex.dispatcher_agent.types import (
    DispatcherState,
)
from contextunity.router.cortex.services.dispatcher_runtime_dependencies import (
    ConfigurationError,
    extract_message_content,
    is_dispatcher_state,
    is_object_list,
    logger,
    validated_dispatcher_stream_event,
)
from contextunity.router.cortex.types import ExecutionMetadata, StateUpdate


class _DispatcherStateSnapshot(Protocol):
    values: dict[str, object]


class _DispatcherRuntimeGraph(Protocol):
    checkpointer: object | None

    async def aget_state(self, config: RunnableConfig, /) -> _DispatcherStateSnapshot: ...

    async def ainvoke(
        self,
        input: DispatcherState,
        /,
        *,
        config: RunnableConfig | None = None,
    ) -> object: ...

    def astream(
        self,
        input: DispatcherState,
        /,
        *,
        config: RunnableConfig | None = None,
    ) -> AsyncIterator[StateUpdate]: ...


class DispatcherRuntimeMixin[GraphT: _DispatcherRuntimeGraph]:
    """Runtime methods composed into :class:`DispatcherService`."""

    _graph: GraphT | None

    def _ensure_initialized(self) -> None: ...

    @property
    def graph(self) -> GraphT: ...

    def _build_state(
        self,
        messages: Sequence[BaseMessage],
        tenant_id: str,
        session_id: str,
        platform: str,
        metadata: ExecutionMetadata | None,
        max_iterations: int,
        allowed_tools: list[str] | None,
        denied_tools: list[str] | None,
        trace_id: str,
        access_token: ContextToken,
    ) -> DispatcherState: ...

    def _build_config(
        self,
        tenant_id: str,
        session_id: str,
        platform: str,
        metadata: ExecutionMetadata | None,
        access_token: ContextToken,
    ) -> RunnableConfig: ...

    async def _deduplicate_messages(
        self,
        messages: Sequence[BaseMessage],
        config: RunnableConfig,
    ) -> Sequence[BaseMessage]:
        """Remove messages that already exist in the checkpoint.

        Strategy:
        1. Load existing messages from checkpoint.
        2. Extract content strings from both existing and incoming.
        3. Find the longest suffix of incoming that overlaps with existing.
        4. Return only the non-overlapping tail.

        If no checkpointer or no overlap → return original messages unchanged.
        """
        if self._graph is None or self._graph.checkpointer is None or not messages:
            return messages

        try:
            state_now = await self._graph.aget_state(config)
            existing_raw = state_now.values.get("messages", [])
            if not is_object_list(existing_raw) or not existing_raw:
                return messages
            existing_msgs = existing_raw
        except Exception as e:  # graceful-degrade: dedup falls back to full message list
            logger.warning("Dedup: failed to read state: %s", e)
            return messages

        existing_contents = [extract_message_content(message) for message in existing_msgs]
        incoming_contents = [extract_message_content(message) for message in messages]

        # Find the longest overlap: the tail of existing that matches a
        # prefix of incoming.  We want the earliest point in incoming
        # where the whole remaining existing tail has already been seen.
        #
        # Simpler approach: walk incoming backwards & find where the last
        # existing message appears. Everything after that is new.
        last_existing_content = existing_contents[-1]

        # Check from the END of incoming backwards to find the latest position
        # where last_existing_content appears (the client may have re-sent
        # partial history).
        cut_point = -1
        for i in range(len(incoming_contents) - 1, -1, -1):
            if incoming_contents[i] == last_existing_content:
                cut_point = i
                break

        if cut_point >= 0:
            new_msgs = messages[cut_point + 1 :]
            if not new_msgs:
                return messages
            if len(new_msgs) < len(messages):
                logger.debug(
                    "Dedup: stripped %d existing msgs, keeping %d new",
                    cut_point + 1,
                    len(new_msgs),
                )
            return new_msgs

        # No overlap found — client sent entirely new messages.
        # This is fine, pass them through.
        return messages

    async def invoke(
        self,
        messages: Sequence[BaseMessage],
        *,
        access_token: ContextToken,
        tenant_id: str | None = None,
        session_id: str = "default",
        platform: str = "api",
        metadata: ExecutionMetadata | None = None,
        max_iterations: int = 10,
        allowed_tools: list[str] | None = None,
        denied_tools: list[str] | None = None,
        trace_id: str | None = None,
    ) -> DispatcherState:
        """Invoke the dispatcher agent.

        Args:
            messages: List of LangChain BaseMessage objects
            access_token: ContextToken for capability-based access control
            tenant_id: Explicit target tenant. Omit only for a single-tenant token.
            session_id: Session identifier
            platform: Platform identifier (api, web, telegram, etc.)
            metadata: Additional metadata
            max_iterations: Maximum number of agent iterations
            allowed_tools: Explicit tool allowlist. ``None`` derives from token; empty denies all.
            denied_tools: List of denied tool names (blacklist)
            trace_id: Distributed trace ID (auto-generated if not provided)

        Returns:
            Final state dict from graph execution
        """
        import uuid

        self._ensure_initialized()

        from contextunity.router.service.mixins.execution.helpers import (
            resolve_dispatcher_tenant_id,
        )

        tenant_id = resolve_dispatcher_tenant_id(tenant_id, access_token)

        if trace_id is None:
            trace_id = uuid.uuid4().hex

        config = self._build_config(tenant_id, session_id, platform, metadata, access_token)

        # Deduplicate messages if checkpointer is active to avoid history explosion
        messages = await self._deduplicate_messages(messages, config)

        state = self._build_state(
            messages,
            tenant_id,
            session_id,
            platform,
            metadata,
            max_iterations,
            allowed_tools,
            denied_tools,
            trace_id,
            access_token,
        )

        result_raw = await self.graph.ainvoke(state, config=config)

        if is_dispatcher_state(result_raw):
            return result_raw
        raise ConfigurationError(
            message=(
                "Dispatcher graph returned invalid state "
                f"({type(result_raw).__name__}); refusing to discard graph output."
            )
        )

    async def stream(
        self,
        messages: Sequence[BaseMessage],
        *,
        access_token: ContextToken,
        tenant_id: str | None = None,
        session_id: str = "default",
        platform: str = "api",
        metadata: ExecutionMetadata | None = None,
        max_iterations: int = 10,
        allowed_tools: list[str] | None = None,
        denied_tools: list[str] | None = None,
        trace_id: str | None = None,
    ) -> AsyncIterator[StateUpdate]:
        """Stream results from the dispatcher agent.

        Args:
            messages: List of messages (LangChain format)
            access_token: ContextToken for capability-based access control
            tenant_id: Explicit target tenant. Omit only for a single-tenant token.
            session_id: Session identifier
            platform: Platform identifier
            metadata: Additional metadata
            max_iterations: Maximum number of agent iterations
            allowed_tools: Explicit tool allowlist. ``None`` derives from token; empty denies all.
            denied_tools: List of denied tool names (blacklist)
            trace_id: Optional distributed trace identity; a new value is
                generated when omitted.

        Yields:
            Events from graph execution
        """
        self._ensure_initialized()

        import uuid

        from contextunity.router.service.mixins.execution.helpers import (
            resolve_dispatcher_tenant_id,
        )

        tenant_id = resolve_dispatcher_tenant_id(tenant_id, access_token)

        if trace_id is None:
            trace_id = uuid.uuid4().hex

        config = self._build_config(tenant_id, session_id, platform, metadata, access_token)

        # Deduplicate messages if checkpointer is active
        messages = await self._deduplicate_messages(messages, config)

        state = self._build_state(
            messages,
            tenant_id,
            session_id,
            platform,
            metadata,
            max_iterations,
            allowed_tools,
            denied_tools,
            trace_id,
            access_token,
        )

        async for event in self.graph.astream(state, config=config):
            yield validated_dispatcher_stream_event(event)


__all__ = ["DispatcherRuntimeMixin"]

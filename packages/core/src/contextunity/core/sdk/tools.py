"""ContextUnity SDK — Federated Tool Registration and Dispatch.

Projects register tools with ``@federated_tool("name")`` and the SDK builds
the unified ``tool_handler`` callback automatically.

Usage in project code::

    from contextunity.core.sdk.tools import federated_tool

    @federated_tool("medical_sql")
    def execute_medical_sql(sql: str, *, ctx: FederatedToolCallContext) -> dict:
        '''All tools execute within your project process.
        The SDK automatically connects them to the Router via gRPC BiDi stream.
        '''
        assert ctx.caller_tenant
        return execute_safe_query(sql)

    @federated_tool("store_news_results")
    async def store_news(posts: list[dict], *, ctx: FederatedToolCallContext) -> dict:
        ...
        return {"status": "stored", "count": len(posts)}

The registry is consumed by ``register_and_start()`` as a fallback when no
explicit ``tool_handler`` is provided. ``ToolRegistry.execute()`` exposes the
same dispatch contract for in-process callers such as durable workflows.
"""

from __future__ import annotations

import abc
import asyncio
import inspect
import logging
from collections.abc import Callable, Coroutine
from typing import TYPE_CHECKING, Any, TypeVar, cast

if TYPE_CHECKING:
    from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
    from contextunity.core.sdk.types import ToolHandler

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Base tool hierarchy
# ---------------------------------------------------------------------------


class BaseTool(abc.ABC):
    """Abstract base class for all federated tools.

    Subclass this to create custom tool execution strategies (e.g. remote
    invocation, workflow-backed tools). The registry accepts any ``BaseTool``.

    Subclasses **must** implement ``execute()`` (async path, used by
    ``ToolRegistry.execute()`` inside a running loop) and **may** override
    ``execute_sync()`` (sync path, used by ``build_handler()``).

    The default ``execute_sync()`` delegates to ``asyncio.run(self.execute(...))``.
    Override it in subclasses whose tools touch sync-only frameworks
    (e.g. Django ORM) that forbid being called from within an event loop.
    """

    name: str

    @abc.abstractmethod
    async def execute(
        self,
        args: dict[str, object],
        auth_ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        """Async execution — used when a running event loop is available."""

    def execute_sync(
        self,
        args: dict[str, object],
        auth_ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        """Sync execution — used by ``build_handler()`` from a plain thread.

        Default implementation creates a new event loop via ``asyncio.run()``.
        Override for sync-native tools (Django ORM, blocking I/O) that must
        not run inside an event loop.
        """
        return asyncio.run(self.execute(args, auth_ctx))


class FunctionTool(BaseTool):
    """A tool created by wrapping a plain function via ``@federated_tool``."""

    def __init__(self, name: str, fn: Callable[..., object]) -> None:
        self.name = name
        self.fn = fn
        self.is_async = inspect.iscoroutinefunction(fn)
        # Cache parameter names for arg injection.
        # follow_wrapped=False preserves the runtime wrapper signature used by
        # Toolkit bridge functions (ctx injection happens there).
        self.sig_params = set(
            inspect.signature(fn, follow_wrapped=False).parameters.keys(),
        )

    def _build_call_kwargs(
        self,
        args: dict[str, object],
        auth_ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        """Build keyword arguments for the wrapped function."""
        call_kwargs: dict[str, object] = {}
        for key, value in args.items():
            if key in self.sig_params:
                call_kwargs[key] = value

        if "ctx" in self.sig_params:
            call_kwargs["ctx"] = auth_ctx

        # Pass through extra kwargs if the function accepts **kwargs
        has_var_keyword = any(
            p.kind == inspect.Parameter.VAR_KEYWORD
            for p in inspect.signature(self.fn, follow_wrapped=False).parameters.values()
        )
        if has_var_keyword:
            for key, value in args.items():
                if key not in call_kwargs:
                    call_kwargs[key] = value

        return call_kwargs

    @staticmethod
    def _normalize_result(result: object) -> dict[str, object]:
        if not isinstance(result, dict):
            return {"result": result}
        return dict(result)

    async def execute(
        self,
        args: dict[str, object],
        auth_ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        call_kwargs = self._build_call_kwargs(args, auth_ctx)
        result = self.fn(**call_kwargs)
        if inspect.isawaitable(result):
            result = await result
        return self._normalize_result(result)

    def execute_sync(
        self,
        args: dict[str, object],
        auth_ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        """Sync path — sync tools run directly, async tools via ``asyncio.run()``.

        This avoids creating an event loop for sync Django ORM tools,
        which would trigger Django's ``async_unsafe`` guard.
        """
        call_kwargs = self._build_call_kwargs(args, auth_ctx)
        if self.is_async:
            coro = cast(Coroutine[Any, Any, object], self.fn(**call_kwargs))
            return self._normalize_result(asyncio.run(coro))
        return self._normalize_result(self.fn(**call_kwargs))


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class ToolRegistry:
    """Singleton registry of ``BaseTool`` objects.

    Thread-safe for registration (decoration happens at import time).
    The built handler is called from a single BiDi stream thread.
    """

    _tools: dict[str, BaseTool] = {}

    @classmethod
    def register(cls, tool: BaseTool) -> None:
        """Register a tool instance. Called by the ``@federated_tool`` decorator."""
        if tool.name in cls._tools:
            existing = cls._tools[tool.name]
            raise ValueError(f"Federated tool '{tool.name}' already registered (existing: {type(existing).__name__})")
        cls._tools[tool.name] = tool
        logger.debug("Registered federated tool: %s", tool.name)

    @classmethod
    def has_tools(cls) -> bool:
        """Return True if any tools are registered."""
        return bool(cls._tools)

    @classmethod
    def tool_names(cls) -> list[str]:
        """Return list of registered tool names."""
        return list(cls._tools.keys())

    @classmethod
    async def execute(
        cls,
        tool_name: str,
        args: dict[str, object],
        auth_ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        """Execute a registered tool inside an existing event loop."""
        tool = cls._tools.get(tool_name)
        if tool is None:
            registered = ", ".join(sorted(cls._tools.keys()))
            raise ValueError(f"Unknown federated tool: '{tool_name}'. Registered: [{registered}]")

        return await tool.execute(args, auth_ctx)

    @classmethod
    def build_handler(cls) -> ToolHandler | None:
        """Build a unified tool_handler callback from all registered tools.

        Returns None if no tools are registered.
        The returned handler has the standard SDK signature:
            (tool_name: str, args: dict, auth_ctx: FederatedToolCallContext) -> dict

        Uses ``tool.execute_sync()`` — each tool subclass controls whether
        it runs directly or through ``asyncio.run()``.
        """
        if not cls._tools:
            return None

        # Snapshot the registry so late registrations don't cause races
        tools = dict(cls._tools)

        def handler(
            tool_name: str,
            args: dict[str, object],
            auth_ctx: FederatedToolCallContext,
        ) -> dict[str, object]:
            tool = tools.get(tool_name)
            if tool is None:
                registered = ", ".join(sorted(tools.keys()))
                raise ValueError(f"Unknown federated tool: '{tool_name}'. Registered: [{registered}]")

            return tool.execute_sync(args, auth_ctx)

        return handler

    @classmethod
    def clear(cls) -> None:
        """Clear all registrations. Used in tests."""
        cls._tools.clear()


# ---------------------------------------------------------------------------
# @federated_tool decorator
# ---------------------------------------------------------------------------

_F = TypeVar("_F", bound=Callable[..., object])


def federated_tool(name: str) -> Callable[[_F], _F]:
    """Decorator to register a project-side federated tool.

    The decorated function receives **typed keyword arguments** extracted
    from the raw ``args`` dict, plus an optional ``ctx`` parameter of type
    ``FederatedToolCallContext`` (injected automatically if declared).

    Async functions are supported — the SDK wraps them with ``asyncio.run()``.

    Args:
        name: Tool name as declared in ``contextunity.project.yaml`` under
              ``router.graph.<id>.nodes[*].tool_binding: federated:<name>``.

    Example::

        @federated_tool("medical_sql")
        def execute_sql(sql: str, *, ctx: FederatedToolCallContext) -> dict:
            '''All tools execute within your project process.
            The SDK automatically connects them to the Router via gRPC BiDi stream.
            '''
            assert ctx.caller_tenant
            return run_query(sql)

        @federated_tool("publish_post")
        async def publish(post_id: int, *, ctx: FederatedToolCallContext) -> dict:
            '''All tools execute within your project process.
            The SDK automatically connects them to the Router via gRPC BiDi stream.
            '''
            assert ctx.caller_tenant
            await send_to_telegram(post_id)
            return {"status": "published"}
    """

    def decorator(fn: _F) -> _F:
        tool = FunctionTool(name, fn)
        ToolRegistry.register(tool)
        return fn

    return decorator


__all__ = [
    "BaseTool",
    "FunctionTool",
    "ToolRegistry",
    "federated_tool",
]

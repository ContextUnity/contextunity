"""Federated toolkit framework — ``@tool`` decorator and ``FederatedToolkit`` base.
Consumer projects subclass :class:`FederatedToolkit` and annotate methods
with :func:`tool` to expose them as federated BiDi tools.  At manifest
registration time, the SDK discovers these tools, serialises their schemas,
and sends them to Router so the LLM can invoke them over the persistent
``ToolExecutorStream``.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import TYPE_CHECKING, ClassVar, Literal

if TYPE_CHECKING:
    from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext

from contextunity.core.exceptions import ContextUnityError, register_error
from pydantic import BaseModel, ConfigDict, Field


@register_error("TOOLKIT_RESOLUTION_ERROR")
class ToolkitResolutionError(ContextUnityError):
    """Raised when toolkit resolution fails (unknown name, duplicate, etc.)."""

    code: str = "TOOLKIT_RESOLUTION_ERROR"


class ToolConfig(BaseModel, frozen=True):
    """Per-tool runtime configuration."""

    model_config = ConfigDict(extra="forbid")

    timeout: int = Field(default=30, ge=1)
    retries: int = Field(default=2, ge=0, le=10)
    retry_policy: Literal["exponential", "linear", "none"] = "exponential"


class ToolDefinition(BaseModel, arbitrary_types_allowed=True):
    """Internal definition of a registered federated tool."""

    model_config = ConfigDict(extra="forbid")
    name: str
    fn: Callable[..., object]
    config: ToolConfig


def tool(
    name: str | None = None,
    *,
    timeout: int = 30,
    retries: int = 2,
    retry_policy: Literal["exponential", "linear", "none"] = "exponential",
):
    """Mark a method as a federated tool.

    Args:
        name: Explicit tool name override. If None, the function name is used.
        timeout: Execution timeout in seconds.
        retries: Maximum number of retry attempts.
        retry_policy: Retry strategy (exponential, linear, or none).

    Returns:
        Callable: The decorator function wrapping the target method.
    """
    config = ToolConfig(timeout=timeout, retries=retries, retry_policy=retry_policy)

    def decorator(fn: Callable[..., object]) -> Callable[..., object]:
        """Wrap the target function with tool metadata.

        Args:
            fn: The function/method to wrap.

        Returns:
            Callable[..., object]: The wrapped function/method.

        Raises:
            TypeError: If @tool is applied to a callable without a __name__ attribute
                and no explicit name is provided.
        """
        tool_name = name or getattr(fn, "__name__", None)
        if tool_name is None:
            raise TypeError("@tool() requires an explicit name= argument for callables without __name__")
        setattr(fn, "_tool_name", tool_name)
        setattr(fn, "_tool_config", config)
        return fn

    return decorator


class FederatedToolkit:
    """Base class for federated tool groups."""

    _registry: ClassVar[dict[str, type[FederatedToolkit]]] = {}
    ctx: FederatedToolCallContext | None = None

    def __init_subclass__(cls, stateful: bool = False, **kwargs):
        """Register the subclass as a federated toolkit.

        Args:
            stateful: Whether the toolkit maintains internal state.
            **kwargs: Additional keyword arguments passed to superclass.

        Raises:
            ToolkitResolutionError: If a toolkit with the same name is already registered.
        """
        super().__init_subclass__(**kwargs)
        cls._stateful = stateful
        name = cls.__name__
        if name in cls._registry:
            raise ToolkitResolutionError(f"Toolkit '{name}' already registered by {cls._registry[name].__module__}")
        cls._registry[name] = cls

    @classmethod
    def resolve(cls, name: str) -> type[FederatedToolkit]:
        """Resolve a toolkit by its registered name.

        Args:
            name: The registered name of the toolkit.

        Returns:
            The corresponding FederatedToolkit subclass.

        Raises:
            ToolkitResolutionError: If the toolkit name is not registered.
        """
        if name not in cls._registry:
            registered = ", ".join(sorted(cls._registry))
            raise ToolkitResolutionError(f"Unknown toolkit '{name}'. Registered: [{registered}]")
        return cls._registry[name]

    @classmethod
    def discover_tools(cls, *args: object, **kwargs: object) -> dict[str, ToolDefinition]:
        """Discover and instantiate all tools annotated with @tool in this toolkit.

        Args:
            *args: Positional arguments passed to the toolkit constructor.
            **kwargs: Keyword arguments passed to the toolkit constructor.

        Returns:
            A dictionary mapping tool names to their corresponding ToolDefinition.
        """
        tools = {}
        _shared_instance = cls(*args, **kwargs) if getattr(cls, "_stateful", False) else None

        for attr_name in dir(cls):
            method = getattr(cls, attr_name)
            if hasattr(method, "_tool_config"):

                def create_wrapper(m=method, tk_cls=cls, tk_instance=_shared_instance):
                    """Create a wrapper function that binds the tool context.

                    Args:
                        m: The tool method to wrap.
                        tk_cls: The toolkit class.
                        tk_instance: The shared toolkit instance if stateful, otherwise None.

                    Returns:
                        Callable: An async wrapper function that executes the method.
                    """

                    @functools.wraps(m)
                    async def wrapper(*a, ctx=None, **kw):
                        """Execute the bound tool function with injected context.

                        Args:
                            *a: Positional arguments for the tool.
                            ctx: The federated tool call context.
                            **kw: Keyword arguments for the tool.

                        Returns:
                            object: The result of executing the tool function.
                        """
                        instance = tk_instance if tk_instance is not None else tk_cls()
                        # Inject ctx dynamically
                        instance.ctx = ctx
                        return await m(instance, *a, **kw)

                    return wrapper

                tools[method._tool_name] = ToolDefinition(
                    name=method._tool_name,
                    fn=create_wrapper(),
                    config=method._tool_config,
                )
        return tools

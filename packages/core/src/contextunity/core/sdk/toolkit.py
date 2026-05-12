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
    """Mark a method as a federated tool."""
    config = ToolConfig(timeout=timeout, retries=retries, retry_policy=retry_policy)

    def decorator(fn: Callable[..., object]) -> Callable[..., object]:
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
        super().__init_subclass__(**kwargs)
        cls._stateful = stateful
        name = cls.__name__
        if name in cls._registry:
            raise ToolkitResolutionError(f"Toolkit '{name}' already registered by {cls._registry[name].__module__}")
        cls._registry[name] = cls

    @classmethod
    def resolve(cls, name: str) -> type[FederatedToolkit]:
        if name not in cls._registry:
            registered = ", ".join(sorted(cls._registry))
            raise ToolkitResolutionError(f"Unknown toolkit '{name}'. Registered: [{registered}]")
        return cls._registry[name]

    @classmethod
    def discover_tools(cls, *args: object, **kwargs: object) -> dict[str, ToolDefinition]:
        tools = {}
        _shared_instance = cls(*args, **kwargs) if getattr(cls, "_stateful", False) else None

        for attr_name in dir(cls):
            method = getattr(cls, attr_name)
            if hasattr(method, "_tool_config"):

                def create_wrapper(m=method, tk_cls=cls, tk_instance=_shared_instance):
                    @functools.wraps(m)
                    async def wrapper(*a, ctx=None, **kw):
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

"""Typed runtime dependencies for trusted dispatcher graph composition."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeAlias

from contextunity.core.types import JsonDict
from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool


@dataclass(frozen=True)
class DispatcherToolCall:
    """Validated dispatcher tool-call fields passed to the execution port."""

    name: str
    call_id: str
    args: JsonDict


@dataclass(frozen=True)
class DispatcherToolRequest:
    """Sanitized metadata available to trusted dispatcher tool selection."""

    project_id: str
    allowed_tools: tuple[str, ...]
    denied_tools: tuple[str, ...]
    hitl_approved: bool
    tenant_id: str | None
    iteration: int


@dataclass(frozen=True)
class DispatcherModelRequest:
    """Sanitized metadata available to trusted dispatcher model selection."""

    model_name: str
    tenant_id: str
    session_id: str
    trace_id: str | None
    iteration: int


@dataclass(frozen=True)
class DispatcherProviderModel:
    """Select the canonical provider-backed dispatcher model invocation."""


@dataclass(frozen=True)
class DispatcherModelResponse:
    """Provide a typed deterministic dispatcher model response."""

    response: BaseMessage


@dataclass(frozen=True)
class DispatcherModelFailure:
    """Provide a typed deterministic dispatcher model failure."""

    error: Exception


DispatcherModelSelection: TypeAlias = (
    DispatcherProviderModel | DispatcherModelResponse | DispatcherModelFailure
)


class DispatcherModelPort(Protocol):
    """External dispatcher model selection from sanitized execution metadata."""

    def select(self, request: DispatcherModelRequest) -> DispatcherModelSelection: ...


class DispatcherToolPort(Protocol):
    """External dispatcher tool discovery, selection, and execution."""

    def all_tools(self) -> list[BaseTool]: ...

    def available_tools(self, request: DispatcherToolRequest) -> list[BaseTool]: ...

    def executable_tools(self, request: DispatcherToolRequest) -> list[BaseTool]: ...

    async def invoke(
        self,
        *,
        tool: BaseTool,
        call: DispatcherToolCall,
        tenant_id: str,
        config: RunnableConfig,
    ) -> str: ...


@dataclass(frozen=True)
class DispatcherRuntimePorts:
    """Trusted local dependencies captured by a compiled dispatcher graph."""

    model: DispatcherModelPort
    tools: DispatcherToolPort


class _DefaultDispatcherModelPort:
    """Production selector retaining canonical dispatcher model invocation."""

    def select(self, request: DispatcherModelRequest) -> DispatcherModelSelection:
        del request
        return DispatcherProviderModel()


class _DefaultDispatcherToolPort:
    """Production adapter preserving manifest discovery and effect-gateway execution."""

    def all_tools(self) -> list[BaseTool]:
        from contextunity.router.modules.tools import discover_all_tools

        return discover_all_tools()

    def available_tools(self, request: DispatcherToolRequest) -> list[BaseTool]:
        from contextunity.router.modules.tools import discover_tools_for_project

        return discover_tools_for_project(request.project_id)

    def executable_tools(self, request: DispatcherToolRequest) -> list[BaseTool]:
        tools = self.available_tools(request)
        if "*" in request.allowed_tools:
            return tools
        if not request.allowed_tools:
            return []
        allowed_tools = set(request.allowed_tools)
        return [tool for tool in tools if tool.name in allowed_tools]

    async def invoke(
        self,
        *,
        tool: BaseTool,
        call: DispatcherToolCall,
        tenant_id: str,
        config: RunnableConfig,
    ) -> str:
        from contextunity.router.cortex.tool_gateway import ToolEffectPolicy, ToolInvocationGateway
        from contextunity.router.langchain_boundaries import invoke_tool_arun
        from contextunity.router.modules.tools.secure import SecureTool

        capability_id = (
            tool.required_permission or f"tool:{tool.name}"
            if isinstance(tool, SecureTool)
            else f"tool:{tool.name}"
        )
        policy = (
            ToolEffectPolicy.read_only(
                adapter_id=f"secure-tool:{tool.name}", capability_id=capability_id
            )
            if isinstance(tool, SecureTool) and tool.effect_policy == "read_only"
            else ToolEffectPolicy.unknown(
                adapter_id=f"secure-tool:{tool.name}", capability_id=capability_id
            )
        )
        _ = tenant_id
        outcome = await ToolInvocationGateway().invoke(
            tool_name=call.name,
            policy=policy,
            operation=lambda: invoke_tool_arun(tool, call.args, config=config),
        )
        return str(outcome.result)


def default_dispatcher_runtime_ports() -> DispatcherRuntimePorts:
    """Create production runtime ports without retaining shared mutable state."""
    return DispatcherRuntimePorts(
        model=_DefaultDispatcherModelPort(),
        tools=_DefaultDispatcherToolPort(),
    )


__all__ = [
    "DispatcherModelFailure",
    "DispatcherModelPort",
    "DispatcherModelRequest",
    "DispatcherModelResponse",
    "DispatcherModelSelection",
    "DispatcherProviderModel",
    "DispatcherRuntimePorts",
    "DispatcherToolCall",
    "DispatcherToolPort",
    "DispatcherToolRequest",
    "default_dispatcher_runtime_ports",
]

"""Opaque production-owned dispatcher model invocation boundary."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from contextunity.core.types import is_object_dict
from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool

from contextunity.router.cortex.dispatcher_agent.prompts import SYSTEM_PROMPT
from contextunity.router.cortex.dispatcher_agent.runtime_ports import (
    DispatcherModelFailure,
    DispatcherModelResponse,
    DispatcherModelSelection,
    DispatcherProviderModel,
)
from contextunity.router.cortex.types import GraphState
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext


@runtime_checkable
class _ToolBoundModel(Protocol):
    """Tool-bound LangChain invocation surface used by the canonical gateway."""

    async def ainvoke(self, input: list[BaseMessage]) -> BaseMessage: ...


@runtime_checkable
class _ToolBindableModel(Protocol):
    """Registry model surface capable of receiving dispatcher tool schemas."""

    def bind_tools(self, tools: Sequence[BaseTool], /) -> _ToolBoundModel: ...


@dataclass(frozen=True)
class DispatcherModelExecution:
    """Resolved canonical model capability unavailable to injected ports."""

    selection: DispatcherModelSelection
    model_name: str
    model: _ToolBindableModel | None
    supports_tool_binding: bool


def resolve_dispatcher_model(
    *,
    selection: DispatcherModelSelection,
    model_name: str,
    project_id: str,
    tenant_id: str,
) -> DispatcherModelExecution:
    """Resolve the provider model only for the canonical production selection."""
    if not isinstance(selection, DispatcherProviderModel):
        return DispatcherModelExecution(
            selection=selection,
            model_name=model_name,
            model=None,
            supports_tool_binding=True,
        )

    from contextunity.router.modules.models import model_registry

    model = model_registry.create_llm(
        model_name,
        project_id=project_id,
        tenant_id=tenant_id,
    )
    tool_model = model if isinstance(model, _ToolBindableModel) else None
    return DispatcherModelExecution(
        selection=selection,
        model_name=model_name,
        model=tool_model,
        supports_tool_binding=tool_model is not None,
    )


def _resolve_system_prompt(state: GraphState) -> str:
    """Read the dispatcher system prompt inside the non-injectable owner."""
    metadata = state.get("metadata")
    system_prompt = metadata.get("system_prompt") if is_object_dict(metadata) else None
    if not isinstance(system_prompt, str) or not system_prompt:
        meta = state.get("meta")
        system_prompt = meta.get("system_prompt") if is_object_dict(meta) else None
    return system_prompt if isinstance(system_prompt, str) and system_prompt else SYSTEM_PROMPT


async def invoke_dispatcher_model(
    *,
    execution: DispatcherModelExecution,
    state: GraphState,
    tools: Sequence[BaseTool],
    config: RunnableConfig,
    context: ModelInvocationContext,
) -> BaseMessage:
    """Assemble raw prompts and invoke the canonical model gateway internally."""
    if isinstance(execution.selection, DispatcherModelResponse):
        return execution.selection.response
    if isinstance(execution.selection, DispatcherModelFailure):
        raise execution.selection.error
    if execution.model is None:
        raise RuntimeError("Dispatcher model invocation requires a tool-capable model")

    from contextunity.router.modules.models.langchain_gateway import (
        invoke_langchain_tool_bound_model,
    )

    messages = [SystemMessage(content=_resolve_system_prompt(state)), *state["messages"]]
    return await invoke_langchain_tool_bound_model(
        execution.model.bind_tools(tools),
        messages,
        config=config,
        model_key=execution.model_name,
        context=context,
    )


__all__ = ["invoke_dispatcher_model", "resolve_dispatcher_model"]

"""Sync and async dispatcher for registered ``FederatedToolkit`` tools."""

from __future__ import annotations

import inspect
from collections.abc import Mapping

from asgiref.sync import async_to_sync
from contextunity.core.narrowing import await_object
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.types import is_object_dict

from .registry import RegisteredTool, ToolRegistry


class ToolDispatcher:
    """Validate arguments and invoke registered federated tools sync or async."""

    def __init__(self, registry: ToolRegistry) -> None:
        self._registry = registry

    @property
    def registry(self) -> ToolRegistry:
        """The underlying ``ToolRegistry`` served by this dispatcher."""
        return self._registry

    def _prepare_arguments(self, entry: RegisteredTool, arguments: Mapping[str, object]) -> dict[str, object]:
        if entry.input_model is None:
            return dict(arguments)
        validated = entry.input_model.model_validate(dict(arguments))
        return {field_name: getattr(validated, field_name) for field_name in entry.input_model.model_fields}

    async def invoke_async(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Invoke a registered tool asynchronously and return its dict envelope."""
        entry = self._registry.get_entry(tool_name)
        call_args = self._prepare_arguments(entry, {} if arguments is None else arguments)
        raw_outcome: object = entry.definition.fn(**call_args, ctx=context)
        raw = await await_object(raw_outcome) if inspect.isawaitable(raw_outcome) else raw_outcome
        if not is_object_dict(raw):
            raise TypeError(f"Tool {tool_name!r} returned {type(raw).__name__}, expected dict[str, object]")
        return raw

    def invoke_sync(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Invoke a registered tool synchronously via ``asgiref.sync.async_to_sync``."""
        return async_to_sync(self.invoke_async)(tool_name, context=context, arguments=arguments)


__all__ = ["ToolDispatcher"]

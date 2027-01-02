"""Sync and async dispatcher for registered ``FederatedToolkit`` tools."""

from __future__ import annotations

import inspect
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import ClassVar, Self

from asgiref.sync import async_to_sync, sync_to_async
from contextunity.core.narrowing import await_object, object_attr
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.types import is_json_dict, is_object_dict, is_object_list, is_object_mapping
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError, field_validator

from .registry import RegisteredTool, ToolRegistry


def _materialize_mapping(node: Mapping[object, object] | dict[str, object], active: set[int]) -> dict[str, object]:
    """Copy the actual entries of ``node``, read once; ``active`` holds the ids of the open containers."""
    result: dict[str, object] = {}
    # The unbound method ignores subclass overrides; ``list`` takes all entries in one step
    for key, item in list(dict[str, object].items(node) if is_object_dict(node) else node.items()):
        if type(key) is not str or key in result:
            raise ValueError("Tool outcome keys must be unique plain strings")
        result[key] = _materialize_json(item, active)
    return result


def _materialize_json(node: object, active: set[int]) -> object:
    """Copy ``node`` into plain built-in JSON types; other types stay as they are for ``is_json_dict`` to reject."""
    if node is None or isinstance(node, bool):
        return node
    if isinstance(node, str):
        return str.__str__(node)
    if isinstance(node, int):
        return int.__int__(node)
    if isinstance(node, float):
        return float.__float__(node)
    if not (is_object_dict(node) or is_object_list(node)):
        return node
    if id(node) in active:
        raise ValueError("Tool outcome contains a reference cycle")
    active.add(id(node))
    try:
        if isinstance(node, list):
            return [_materialize_json(item, active) for item in list[object].copy(node)]
        return _materialize_mapping(node, active)
    finally:
        active.discard(id(node))


def snapshot_json_object(value: object) -> tuple[dict[str, object], str]:
    """Copy a mapping, read once, into plain JSON types and encode the copy as strict UTF-8 JSON.

    Raises ``ValueError`` when ``value`` is not a mapping or has no strict JSON form.
    """
    if not is_object_mapping(value):
        raise ValueError("Payload must be a JSON object")
    try:
        materialized = _materialize_mapping(value, {id(value)})
        if not bool(is_json_dict(materialized)):  # ``bool`` keeps the declared type
            raise ValueError("Payload is not valid JSON")
        encoded = json.dumps(materialized, ensure_ascii=False, allow_nan=False)
        _ = json_loads(encoded)  # rejects lone surrogates and nesting too deep to decode again
    except (RecursionError, ValidationError):
        raise ValueError("Payload is not valid JSON") from None
    return materialized, encoded


def _normalize_outcome_json(value: object) -> str:
    """Encode an envelope or JSON object text as strict UTF-8 JSON; raise ``ValueError`` when it has none."""
    try:
        source = json_loads(str.__str__(value)) if isinstance(value, str) else value
    except ValidationError:
        raise ValueError("Tool outcome payload is not valid JSON") from None
    envelope, encoded = snapshot_json_object(source)
    if not isinstance(envelope.get("ok"), bool):
        raise ValueError("Tool outcome must include a boolean 'ok'")
    return encoded


async def invoke_and_snapshot[T](call: Callable[[], object], *, is_async: bool, snapshot: Callable[[object], T]) -> T:
    """Run ``call``, a sync one off the event loop, and ``snapshot`` its result before other code can change it."""
    if is_async:
        return snapshot(await await_object(call()))

    def run_sync() -> T | Awaitable[object]:
        raw = call()
        return raw if inspect.isawaitable(raw) else snapshot(raw)

    result = await sync_to_async(run_sync, thread_sensitive=True)()
    return snapshot(await await_object(result)) if inspect.isawaitable(result) else result


class ToolOutcome(BaseModel):
    """Immutable tool result: one strict JSON object text from which ``ok`` and every copy are decoded."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    json_text: StrictStr

    _normalize = field_validator("json_text", mode="before")(_normalize_outcome_json)

    @classmethod
    def from_envelope(cls, envelope: Mapping[str, object]) -> Self:
        """Snapshot ``envelope``; raise ``ValidationError`` unless it is strict JSON with a boolean ``ok``."""
        return cls.model_validate({"json_text": envelope})

    @property
    def ok(self) -> bool:
        """The boolean ``ok`` of the envelope."""
        return self.to_dict()["ok"] is True

    def to_dict(self) -> dict[str, object]:
        """Return the envelope as a fresh dict that shares nothing with this outcome."""
        decoded = json_loads(self.json_text)
        if not is_object_dict(decoded):
            raise ValueError("Tool outcome must be a dict or JSON object string")
        return decoded

    def dump_json(self, *, indent: int | None = None) -> str:
        """Return the envelope as strict JSON text."""
        if indent is None:
            return self.json_text
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, allow_nan=False)


def _validate_outcome(tool_name: str, raw: object) -> ToolOutcome:
    """Snapshot a raw tool return; raise ``TypeError`` for a non-dict and ``ValueError`` for a bad envelope."""
    if not is_object_dict(raw):
        raise TypeError(f"Tool {tool_name!r} returned {type(raw).__name__}, expected dict[str, object]")
    try:
        return ToolOutcome.from_envelope(raw)
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"]
        raise ValueError(f"Tool {tool_name!r} returned an invalid JSON outcome: {reason}") from None


@dataclass(frozen=True, slots=True)
class ToolCallRejection:
    """A call refused before the tool runs: an unknown tool, or arguments that its input model rejects."""

    error: KeyError | ValidationError


class ToolDispatcher:
    """Validate arguments and invoke registered federated tools sync or async.

    Only stateless toolkits (``stateful=False``) are supported. The ``stateful=True`` contract relies on a mutable
    ``self.ctx`` of one shared instance, and the dispatcher never writes call context onto a shared instance, so
    the constructor fails closed with ``ValueError``. Each call creates its own toolkit instance with ``self.ctx``
    bound, and passes ``ctx`` when the tool declares it. Async dispatch runs sync tools off the event loop through
    thread-sensitive ``sync_to_async``; sync dispatch runs them directly. Calls overlap without restriction, and
    no call sees the context of another.
    """

    def __init__(self, registry: ToolRegistry) -> None:
        for spec in registry.list_specs():
            toolkit_cls = registry.get_entry(spec.name).toolkit_cls
            if object_attr(toolkit_cls, "_stateful") is True:
                raise ValueError(
                    f"ToolDispatcher does not support stateful=True toolkit {toolkit_cls.__name__!r}; "
                    + "use a stateless FederatedToolkit (stateful=False)"
                )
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

    def _bind_call(
        self, tool_name: str, context: FederatedToolCallContext, arguments: Mapping[str, object] | None
    ) -> tuple[Callable[[], object], bool] | ToolCallRejection:
        """Return the unwrapped tool call and whether the tool is ``async def``, or why the call is refused."""
        try:
            entry = self._registry.get_entry(tool_name)
        except KeyError as error:
            return ToolCallRejection(error)
        implementation = entry.definition.implementation
        if implementation is None:
            raise TypeError(f"Tool {tool_name!r} has no implementation to invoke")
        try:
            call_args = self._prepare_arguments(entry, {} if arguments is None else arguments)
        except ValidationError as error:
            return ToolCallRejection(error)
        if "ctx" in call_args:
            raise TypeError(f"Tool {tool_name!r} argument 'ctx' is reserved for the caller context")
        if "ctx" in inspect.signature(implementation).parameters:
            call_args["ctx"] = context

        def call() -> object:
            instance = entry.toolkit_cls()
            setattr(instance, "ctx", context)  # ``ctx`` is typed as a writable protocol, the context is frozen
            return implementation(instance, **call_args)

        return call, inspect.iscoroutinefunction(implementation)

    def prepare_async(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> Callable[[], Awaitable[ToolOutcome]] | ToolCallRejection:
        """Look up the tool and validate its arguments once; return the call, or why it is refused.

        Raises ``TypeError`` for a missing implementation or an argument named ``ctx``, and every
        exception that an input validator does not turn into a ``ValidationError``.
        """
        bound = self._bind_call(tool_name, context, arguments)
        if isinstance(bound, ToolCallRejection):
            return bound
        call, is_async = bound
        return partial(invoke_and_snapshot, call, is_async=is_async, snapshot=partial(_validate_outcome, tool_name))

    async def invoke_outcome_async(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> ToolOutcome:
        """Invoke a tool and return its validated outcome, running sync tools off the event loop.

        Raises ``KeyError`` for an unknown tool, ``ValidationError`` for arguments its input model
        rejects, ``TypeError`` for a non-dict return, and ``ValueError`` for an invalid JSON envelope.
        """
        prepared = self.prepare_async(tool_name, context=context, arguments=arguments)
        if isinstance(prepared, ToolCallRejection):
            raise prepared.error
        return await prepared()

    def invoke_outcome_sync(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> ToolOutcome:
        """Like ``invoke_outcome_async`` from sync code; only awaitable results enter an event loop."""
        bound = self._bind_call(tool_name, context, arguments)
        if isinstance(bound, ToolCallRejection):
            raise bound.error
        raw, snapshot = bound[0](), partial(_validate_outcome, tool_name)
        if not inspect.isawaitable(raw):
            return snapshot(raw)
        # The snapshot runs on the event loop that awaits ``raw``, before callbacks scheduled there can change it
        return async_to_sync(invoke_and_snapshot)(lambda: raw, is_async=True, snapshot=snapshot)

    async def invoke_async(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Return a fresh dict envelope from ``invoke_outcome_async``."""
        return (await self.invoke_outcome_async(tool_name, context=context, arguments=arguments)).to_dict()

    def invoke_sync(
        self,
        tool_name: str,
        *,
        context: FederatedToolCallContext,
        arguments: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Return a fresh dict envelope from ``invoke_outcome_sync``."""
        return self.invoke_outcome_sync(tool_name, context=context, arguments=arguments).to_dict()


__all__ = ["ToolCallRejection", "ToolDispatcher", "ToolOutcome", "invoke_and_snapshot", "snapshot_json_object"]

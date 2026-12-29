"""Federated toolkit discovery, ToolSpec metadata, and JSON Schema derivation."""

from __future__ import annotations

import importlib
import inspect
import types
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, TypeVar, Union, get_args, get_origin, get_type_hints

from contextunity.core.sdk.toolkit import FederatedToolkit, ToolDefinition
from contextunity.core.types import is_object_dict, is_object_iterable
from pydantic import BaseModel

from django.conf import settings as django_settings

_F = TypeVar("_F")
_INPUT_MODEL_ATTR = "contextunity_input_model"
_IGNORED_PARAMS = frozenset({"self", "cls", "ctx"})
_EMPTY_SCHEMA: dict[str, object] = {"type": "object", "properties": {}, "additionalProperties": False}
_PRIMITIVE_SCHEMAS: dict[object, dict[str, object]] = {
    None: {"type": "null"},
    type(None): {"type": "null"},
    bool: {"type": "boolean"},
    int: {"type": "integer"},
    float: {"type": "number"},
    str: {"type": "string"},
}


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Metadata descriptor for one registered federated tool."""

    name: str
    toolkit: str
    description: str
    parameters: tuple[str, ...]
    input_schema: dict[str, object]

    @property
    def summary(self) -> str:
        """First non-empty line of the tool docstring."""
        for line in self.description.splitlines():
            stripped = line.strip()
            if stripped:
                return stripped
        return ""


@dataclass(frozen=True, slots=True)
class RegisteredTool:
    """Bound tool entry stored inside a ``ToolRegistry`` instance."""

    spec: ToolSpec
    toolkit_cls: type[FederatedToolkit]
    definition: ToolDefinition
    input_model: type[BaseModel] | None


def bind_input(input_model: type[BaseModel]) -> Callable[[_F], _F]:
    """Attach a Pydantic ``BaseModel`` to a ``@tool`` method for schema and validation."""

    def decorate(fn: _F) -> _F:
        setattr(fn, _INPUT_MODEL_ATTR, input_model)
        return fn

    return decorate


def _attached_input_model(impl: object) -> type[BaseModel] | None:
    model: object = getattr(impl, _INPUT_MODEL_ATTR, None)
    if isinstance(model, type) and issubclass(model, BaseModel):
        return model
    return None


def _type_to_schema(annotation: object) -> dict[str, object]:
    """Convert a Python typing annotation into a JSON Schema fragment."""
    if annotation is inspect.Parameter.empty:
        return {}
    if annotation in _PRIMITIVE_SCHEMAS:
        return dict(_PRIMITIVE_SCHEMAS[annotation])
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        raw_model_schema: object = annotation.model_json_schema()
        return raw_model_schema if is_object_dict(raw_model_schema) else {"type": "object"}
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Literal:
        return {"enum": list(args)}
    if origin in (Union, types.UnionType):
        return {"anyOf": [_type_to_schema(arg) for arg in args]}
    if origin in (list, tuple, set, frozenset, Sequence):
        return _array_schema(origin, args)
    if origin in (dict, Mapping):
        return {"type": "object", "additionalProperties": _type_to_schema(args[1])} if len(args) == 2 else {"type": "object"}
    return {}


def _array_schema(origin: object, args: tuple[object, ...]) -> dict[str, object]:
    is_fixed_tuple = origin is tuple and len(args) > 1 and args[1] is not Ellipsis
    if args and not is_fixed_tuple:
        return {"type": "array", "items": _type_to_schema(args[0])}
    return {"type": "array"}


def _derive_signature_schema(impl: object) -> tuple[tuple[str, ...], dict[str, object]]:
    """Derive parameter names and JSON Schema from a typed Python callable."""
    if not callable(impl):
        return (), dict(_EMPTY_SCHEMA)
    sig = inspect.signature(impl)
    try:
        hints = get_type_hints(impl)
    except (NameError, TypeError, AttributeError):
        hints = {}

    param_names: list[str] = []
    properties: dict[str, object] = {}
    required: list[str] = []
    for name, param in sig.parameters.items():
        if name in _IGNORED_PARAMS:
            continue
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        param_names.append(name)
        annotation: object = hints.get(name, param.annotation)
        properties[name] = _type_to_schema(annotation)
        if param.default is inspect.Parameter.empty:
            required.append(name)

    schema: dict[str, object] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return tuple(param_names), schema


def _read_setting_paths(settings_obj: object, name: str) -> tuple[str, ...]:
    raw: object = getattr(settings_obj, name, ())
    if raw is None:
        return ()
    if not is_object_iterable(raw):
        raise ValueError(f"Django setting {name} must be an iterable of dotted strings")
    items: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"Django setting {name} entries must be non-empty strings, got {item!r}")
        items.append(item.strip())
    return tuple(items)


def _import_toolkit(dotted_path: str) -> type[FederatedToolkit]:
    module_path, sep, class_name = dotted_path.rpartition(".")
    if not sep or not module_path or not class_name:
        raise ValueError(f"Invalid toolkit dotted path: {dotted_path!r}")
    try:
        module = importlib.import_module(module_path)
    except ImportError as exc:
        raise ValueError(f"Failed to import toolkit module {module_path!r} from {dotted_path!r}") from exc
    target: object = getattr(module, class_name, None)
    if not (isinstance(target, type) and issubclass(target, FederatedToolkit) and target is not FederatedToolkit):
        raise ValueError(f"Toolkit path {dotted_path!r} does not resolve to a FederatedToolkit subclass")
    return target


class ToolRegistry:
    """Instance-scoped discovery and schema registry for ``FederatedToolkit`` classes."""

    def __init__(self, toolkits: Sequence[type[FederatedToolkit]] = ()) -> None:
        entries: dict[str, RegisteredTool] = {}
        loaded: list[type[FederatedToolkit]] = []
        for toolkit_cls in toolkits:
            if toolkit_cls is FederatedToolkit:
                raise ValueError(f"Expected concrete FederatedToolkit subclass, got {toolkit_cls!r}")
            loaded.append(toolkit_cls)
            for name, definition in sorted(toolkit_cls.discover_tools().items()):
                existing = entries.get(name)
                if existing is not None:
                    raise ValueError(
                        f"Duplicate tool name {name!r} in {existing.toolkit_cls.__name__} and {toolkit_cls.__name__}"
                    )
                impl = definition.implementation
                doc = inspect.getdoc(impl) if callable(impl) else None
                input_model = _attached_input_model(impl)
                if input_model is not None:
                    raw_schema: object = input_model.model_json_schema()
                    schema = raw_schema if is_object_dict(raw_schema) else dict(_EMPTY_SCHEMA)
                    params = tuple(input_model.model_fields.keys())
                else:
                    params, schema = _derive_signature_schema(impl)
                spec = ToolSpec(
                    name=name,
                    toolkit=toolkit_cls.__name__,
                    description=doc or "",
                    parameters=params,
                    input_schema=schema,
                )
                entries[name] = RegisteredTool(
                    spec=spec,
                    toolkit_cls=toolkit_cls,
                    definition=definition,
                    input_model=input_model,
                )
        self._toolkits: tuple[type[FederatedToolkit], ...] = tuple(loaded)
        self._entries: dict[str, RegisteredTool] = entries

    @classmethod
    def from_django_settings(cls, *, settings_obj: object | None = None) -> ToolRegistry:
        """Build a registry from ``CONTEXTUNITY_TOOLKITS`` and ``CONTEXTUNITY_EXCLUDED_TOOLKITS``."""
        source: object = django_settings if settings_obj is None else settings_obj
        configured = _read_setting_paths(source, "CONTEXTUNITY_TOOLKITS")
        excluded = frozenset(_read_setting_paths(source, "CONTEXTUNITY_EXCLUDED_TOOLKITS"))
        toolkits: list[type[FederatedToolkit]] = []
        for dotted_path in configured:
            _, _, bare_name = dotted_path.rpartition(".")
            if dotted_path in excluded or (bare_name and bare_name in excluded):
                continue
            toolkit_cls = _import_toolkit(dotted_path)
            canonical_path = f"{toolkit_cls.__module__}.{toolkit_cls.__qualname__}"
            if toolkit_cls.__name__ in excluded or canonical_path in excluded:
                continue
            toolkits.append(toolkit_cls)
        return cls(toolkits)

    def list_specs(self, *, toolkit: str | None = None) -> tuple[ToolSpec, ...]:
        """Return registered ``ToolSpec`` descriptors sorted deterministically by name."""
        needle = toolkit.lower() if toolkit is not None else None
        specs = [
            entry.spec
            for entry in self._entries.values()
            if needle is None or entry.spec.toolkit.lower() == needle
        ]
        specs.sort(key=lambda item: item.name)
        return tuple(specs)

    def get_spec(self, tool_name: str) -> ToolSpec:
        """Return the ``ToolSpec`` for ``tool_name`` or raise ``KeyError``."""
        entry = self._entries.get(tool_name)
        if entry is None:
            raise KeyError(f"Unknown tool: {tool_name}")
        return entry.spec

    def get_entry(self, tool_name: str) -> RegisteredTool:
        """Return the ``RegisteredTool`` for ``tool_name`` or raise ``KeyError``."""
        entry = self._entries.get(tool_name)
        if entry is None:
            raise KeyError(f"Unknown tool: {tool_name}")
        return entry

    def __contains__(self, tool_name: object) -> bool:
        return isinstance(tool_name, str) and tool_name in self._entries

    def __len__(self) -> int:
        return len(self._entries)


__all__ = ["RegisteredTool", "ToolRegistry", "ToolSpec", "bind_input"]

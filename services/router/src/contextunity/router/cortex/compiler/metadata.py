"""Immutable, non-runnable metadata emitted by successful graph compilation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_object_dict

from contextunity.router.cortex.compiler.types import (
    CompilerNodeSpec,
    TemplateBuildOverrides,
)

GraphSource = Literal["inline", "template"]


@dataclass(frozen=True, slots=True)
class AppliedOverrideMetadata:
    """Canonical serialized override accepted for one compiler node."""

    node_name: str
    values_json: str


@dataclass(frozen=True, slots=True)
class CompiledNodeMetadata:
    """Non-runnable resolved node description recorded after compilation."""

    name: str
    node_type: str
    model: str | None
    prompt_ref: str | None
    tool_binding: str | None
    config_json: str


@dataclass(frozen=True, slots=True)
class GraphRegistrationMetadata:
    """Public immutable registration evidence; it never contains graph callbacks."""

    source: GraphSource
    template_name: str | None
    compiled_nodes: tuple[CompiledNodeMetadata, ...]
    overrides: tuple[AppliedOverrideMetadata, ...]


def _canonical_json(value: object, *, label: str) -> str:
    """Encode validated metadata without retaining mutable caller-owned containers."""
    try:
        return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(message=f"{label} is not valid JSON metadata") from exc


def _optional_str(node_spec: CompilerNodeSpec, key: str) -> str | None:
    """Read a normalized optional string without exposing a raw compiler dictionary."""
    value = node_spec.get(key)
    return value if isinstance(value, str) else None


def compiled_node_metadata(node_spec: CompilerNodeSpec) -> CompiledNodeMetadata:
    """Project a resolved compiler node into immutable public registration metadata."""
    name = node_spec.get("name")
    if not isinstance(name, str):
        raise ConfigurationError(message="Compiled node metadata requires a node name")
    config = node_spec.get("config")
    if not is_object_dict(config):
        raise ConfigurationError(message=f"Compiled node '{name}' has no resolved NodeConfig")
    node_type = node_spec.get("type")
    return CompiledNodeMetadata(
        name=name,
        node_type=node_type if isinstance(node_type, str) else "llm",
        model=_optional_str(node_spec, "model"),
        prompt_ref=_optional_str(node_spec, "prompt_ref"),
        tool_binding=_optional_str(node_spec, "tool_binding"),
        config_json=_canonical_json(dict(config), label=f"Compiled node '{name}' config"),
    )


def applied_override_metadata(
    overrides: TemplateBuildOverrides,
) -> tuple[AppliedOverrideMetadata, ...]:
    """Freeze validated template overrides in deterministic node-name order."""
    return tuple(
        AppliedOverrideMetadata(
            node_name=node_name,
            values_json=_canonical_json(dict(override), label=f"Override for node '{node_name}'"),
        )
        for node_name, override in sorted(overrides.items())
    )


class CompiledNodeMetadataCollector:
    """Internal collector wired into the successful node-addition compiler path."""

    def __init__(self) -> None:
        self._nodes: list[CompiledNodeMetadata] = []

    def record(self, node_spec: CompilerNodeSpec) -> None:
        """Record a node only after its secure executor is attached to the graph."""
        self._nodes.append(compiled_node_metadata(node_spec))

    def freeze(self) -> tuple[CompiledNodeMetadata, ...]:
        """Return an immutable snapshot suitable for public registry inspection."""
        return tuple(self._nodes)


__all__ = [
    "AppliedOverrideMetadata",
    "CompiledNodeMetadata",
    "CompiledNodeMetadataCollector",
    "GraphRegistrationMetadata",
    "GraphSource",
    "applied_override_metadata",
]

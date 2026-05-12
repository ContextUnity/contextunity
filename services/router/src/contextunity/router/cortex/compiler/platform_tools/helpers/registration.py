"""Shared registration helpers for platform tool modules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from pydantic import BaseModel

if TYPE_CHECKING:
    from ...platform_registry import PlatformToolRegistry


@dataclass(frozen=True)
class ToolRegistrationSpec:
    """Declarative spec for one registry entry."""

    binding: str
    executor: Callable[..., Any]
    config_schema: type[BaseModel]
    required_scopes: list[str]


def register_tool_specs(registry: PlatformToolRegistry, specs: list[ToolRegistrationSpec]) -> None:
    """Register all tool specs into PlatformToolRegistry."""
    for spec in specs:
        registry.register(
            binding=spec.binding,
            executor=spec.executor,
            config_schema=spec.config_schema,
            required_scopes=spec.required_scopes,
        )


__all__ = ["ToolRegistrationSpec", "register_tool_specs"]

"""Shared contracts for platform tool executors and adapters."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TypeAlias

from pydantic import BaseModel

from contextunity.router.cortex.types import GraphState

# Platform tool executors receive the full graph state.
# Alias for domain clarity — platform tools use GraphState, not a weaker type.
PlatformState: TypeAlias = GraphState
PlatformResult: TypeAlias = dict[str, object]

PlatformAdapter: TypeAlias = Callable[[PlatformState], Awaitable[PlatformResult]]
"""Async callable: (state) → result."""

PlatformExecutor: TypeAlias = Callable[[PlatformState, BaseModel], Awaitable[PlatformResult]]
"""Async callable: (state, params) → result."""


__all__ = [
    "PlatformAdapter",
    "PlatformExecutor",
    "PlatformResult",
    "PlatformState",
]

"""Internal brain event types (host-neutral).

These events are yielded directly by graph execution nodes.
They form the universal protocol for streaming graph responses to any transport layer
(e.g., gRPC streaming, AG-UI protocol, or raw SDK clients).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal

BrainEventType = Literal[
    "token",
    "citation",
    "suggestion",
    "node_start",
    "node_end",
    "tool_start",
    "tool_end",
    "tool_error",
    "tool_result",
    "llm_start",
    "llm_end",
    "llm_error",
    "error",
]


@dataclass(frozen=True)
class BrainEvent:
    type: BrainEventType
    node: str | None = None
    data: dict[str, object] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

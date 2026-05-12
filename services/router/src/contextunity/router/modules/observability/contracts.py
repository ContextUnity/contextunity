"""Shared contracts for observability tracer mixins."""

from __future__ import annotations

from typing import Any, Protocol, TypeAlias
from uuid import UUID

SpanDict: TypeAlias = dict[str, Any]


class TracerHost(Protocol):
    """Minimum host interface required by tracer mixins."""

    root_spans: list[SpanDict]
    _spans: dict[str, SpanDict]
    _active_custom_spans: dict[str, str]

    def _get_active_parent_list(self, parent_run_id: UUID | None) -> list[SpanDict]: ...

    def _find_span_by_node(self, node_name: str) -> SpanDict | None: ...


def run_key(run_id: UUID | str | None) -> str:
    """Normalize callback run ids to dict-safe string keys."""
    return str(run_id) if run_id is not None else ""


__all__ = ["SpanDict", "TracerHost", "run_key"]

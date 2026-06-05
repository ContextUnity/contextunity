"""TypedDict row shapes for dashboard templates and JSON APIs."""

from __future__ import annotations

from typing import TypedDict

from contextunity.core.types import JsonDict


class LayerStatEntry(TypedDict):
    total_items: int


class MemoryRecentEventRow(TypedDict):
    event_type: str
    user_id: str
    created_at: str
    content: str
    tenant_id: str


class MemoryEventListRow(TypedDict):
    data_type: str
    user_id: str
    tenant_id: str
    created_at: str
    content: str


class EventSearchRow(TypedDict):
    id: str
    event_type: str
    agent_id: str
    created_at: str
    content: str
    trace_id: str
    session_id: str


class EventDetailRow(TypedDict):
    id: str
    event_type: str
    agent_id: str
    trace_id: str
    session_id: str
    created_at: str
    content: str
    metadata: JsonDict

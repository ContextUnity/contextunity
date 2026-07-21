"""Centralized schemas for contextunity.worker."""

from __future__ import annotations

from typing import TypedDict

from contextunity.core.types import JsonDict


class RetentionStats(TypedDict):
    """Result of an conversation history memory retention cleanup job."""

    tenant_id: str
    retention_days: int
    total_before: int
    deleted_count: int
    distilled_facts: int
    duration_ms: int
    dry_run: bool
    timestamp: str


class ConversationRecordDict(TypedDict, total=False):
    """A single conversation_record from Brain memory."""

    id: str
    user_id: str
    tenant_id: str
    content: str
    created_at: str
    metadata: JsonDict
    source_hash: str
    graph_run_id: str

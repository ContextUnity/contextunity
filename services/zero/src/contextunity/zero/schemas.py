"""Centralized schemas and type definitions for contextunity.zero."""

from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class ZeroState(TypedDict):
    """State for the contextunity.zero privacy pipeline graph."""

    # Identity
    session_id: str
    tenant_id: str

    # Input
    raw_prompt: str
    messages: list[dict[str, Any]]

    # Privacy pipeline
    anonymized_prompt: str
    persona_name: str
    persona_injected: bool
    final_prompt: str  # After persona injection

    # LLM
    llm_response: str
    restored_response: str

    # Audit
    entities_masked: int
    entity_types: list[str]
    pii_leaked: bool
    latency_ms: float
    audit: dict[str, Any]

    # Control
    error: str
    forward_to_llm: bool  # If False, skip LLM call (dry-run / scan-only)


class ZeroStateUpdate(TypedDict, total=False):
    """Partial State update for contextunity.zero graph nodes."""

    session_id: str
    tenant_id: str
    raw_prompt: str
    messages: list[dict[str, Any]]
    anonymized_prompt: str
    persona_name: str
    persona_injected: bool
    final_prompt: str
    llm_response: str
    restored_response: str
    entities_masked: int
    entity_types: list[str]
    pii_leaked: bool
    latency_ms: float
    audit: dict[str, Any]
    error: str
    forward_to_llm: bool


class ZeroStats(TypedDict):
    """Statistics for the privacy components."""

    active_sessions: int
    total_anonymized: int
    total_deanonymized: int
    total_entities_masked: int
    error: NotRequired[str]

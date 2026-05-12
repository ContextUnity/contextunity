"""Centralized schemas and type definitions for contextunity.zero."""

from typing import Mapping

from typing_extensions import TypedDict


class ZeroAuditRecord(TypedDict):
    """Audit payload produced by the zero privacy graph."""

    session_id: str
    tenant_id: str
    entities_masked: int
    entity_types: list[str]
    pii_leaked: bool
    persona_name: str
    persona_injected: bool
    latency_ms: float
    error: str
    timestamp: float


class ZeroTraceMetadata(TypedDict):
    """Metadata shape sent to Brain trace logging."""

    session_id: str
    entities_masked: int
    entity_types: list[str]
    pii_leaked: bool
    persona_injected: bool
    latency_ms: float
    has_error: bool


class ZeroState(TypedDict):
    """State for the contextunity.zero privacy pipeline graph."""

    # Identity
    session_id: str
    tenant_id: str

    # Input
    raw_prompt: str
    messages: list[dict[str, object]]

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
    audit: ZeroAuditRecord

    # Control
    error: str
    forward_to_llm: bool  # If False, skip LLM call (dry-run / scan-only)


class ZeroStateUpdate(TypedDict, total=False):
    """Partial State update for contextunity.zero graph nodes."""

    session_id: str
    tenant_id: str
    raw_prompt: str
    messages: list[dict[str, object]]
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
    audit: ZeroAuditRecord
    error: str
    forward_to_llm: bool


class ZeroStats(TypedDict):
    """Statistics from ProxyService."""

    active_sessions: int
    total_requests: int
    total_entities_masked: int
    config_enabled: bool
    encryption: str


class MiddlewareStats(TypedDict):
    """Statistics from PrivacyMiddleware."""

    anonymizer: Mapping[str, object]
    config_enabled: bool
    persona_enabled: bool

"""Typed response contracts for SDK client methods.

Each ``TypedDict`` here represents the shape returned by a specific SDK
client method.  Using these instead of ``dict[str, Any]`` gives callers
autocomplete, type-checking, and documentation at the import site.

Convention:
    - Names follow ``{Service}{Operation}Result`` pattern.
    - All fields that may be absent use ``total=False`` or ``NotRequired``.
    - Only **client-visible** fields are declared — internal/debug fields
      stay as ``dict[str, object]`` in the service handler.
"""

from __future__ import annotations

from typing import Any, TypeAlias, TypedDict, TypeGuard

# ---- Shield responses --------------------------------------------------------


class ScanResult(TypedDict):
    """Response from ``ShieldClient.scan()``."""

    passed: bool
    violations: list[dict[str, object]]


class SecretResult(TypedDict, total=False):
    """Response from ``ShieldClient.get_secret()``."""

    path: str
    value: str
    version: int
    tenant_id: str


class PutSecretResult(TypedDict):
    """Response from ``ShieldClient.put_secret()``."""

    path: str
    version: int


class ListSecretsResult(TypedDict):
    """Response from ``ShieldClient.list_secrets()``."""

    secrets: list[dict[str, object]]


class RotateSecretResult(TypedDict):
    """Response from ``ShieldClient.rotate_secret()``."""

    path: str
    new_version: int


class EncryptResult(TypedDict):
    """Response from ``ShieldClient.encrypt()``."""

    ciphertext_b64: str


class DecryptResult(TypedDict):
    """Response from ``ShieldClient.decrypt()``."""

    plaintext: str


class SessionTokenResult(TypedDict):
    """Response from ``ShieldClient.issue_session_token()``."""

    token: str
    project_id: str


class PublicKeyResult(TypedDict):
    """Response from ``ShieldClient.get_project_public_key()``."""

    public_key: str
    algorithm: str


class RotateKeyResult(TypedDict):
    """Response from ``ShieldClient.rotate_project_key()``."""

    new_public_key: str


class ShieldStatsResult(TypedDict, total=False):
    """Response from ``ShieldClient.get_stats()``."""

    secrets_count: int
    projects_count: int
    uptime_seconds: float


# ---- Brain responses ---------------------------------------------------------


class GraphSearchResult(TypedDict):
    """Response from ``BrainClient.graph_search()``."""

    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]


class EpisodeRecord(TypedDict, total=False):
    """Single episodic memory record from Brain."""

    id: str
    user_id: str
    content: str
    session_id: str
    metadata: dict[str, Any]
    created_at: str


class EpisodeStatsResult(TypedDict, total=False):
    """Response from ``BrainClient.get_episode_stats()``."""

    total: int
    oldest: str
    newest: str
    tenant_id: str


class DuckDBMatchResult(TypedDict, total=False):
    """Response from ``BrainClient.match_duckdb()``.

    Brain returns ``duckdb_matches`` (list of match dicts) and
    ``duckdb_leftovers_count`` (int count of unmatched items).
    """

    duckdb_matches: list[dict[str, Any]]
    duckdb_leftovers_count: int


# ---- Router responses --------------------------------------------------------


class ExecuteAgentResult(TypedDict, total=False):
    """Response from ``RouterClient.execute_agent()``."""

    response: str
    session_id: str
    metadata: dict[str, Any]


class ExecuteNodeResult(TypedDict, total=False):
    """Response from ``RouterClient.execute_node()``.

    Router returns the node execution output, the node name, wall-clock
    time, and optional Langfuse tracing fields.
    """

    output: dict[str, Any] | Any
    node_name: str
    execution_ms: int
    langfuse_trace_id: str
    langfuse_trace_url: str


class StreamProgressEvent(TypedDict, total=False):
    """Progress event — emitted per graph node on ``on_chain_start``/``on_chain_end``.

    May contain additional state-input keys spilled from the graph at runtime.
    """

    event_type: str  # "progress"
    node: str
    step: dict[str, Any]


class StreamResultEvent(TypedDict, total=False):
    """Result event — final event with the full serialised graph state."""

    event_type: str  # "result"
    response: str
    messages: list[dict[str, Any]]
    final_output: Any
    intermediate_results: dict[str, Any]
    session_id: str
    metadata: dict[str, Any]
    wall_ms: int
    langfuse_trace_id: str
    langfuse_trace_url: str


class StreamBrainEvent(TypedDict, total=False):
    """Brain event — knowledge-graph side-channel."""

    event_type: str  # "brain_event"
    event: dict[str, Any]


class StreamTerminalEvent(TypedDict, total=False):
    """Terminal event — ``done`` or ``error`` signal."""

    event_type: str  # "done" | "error"


StreamEvent: TypeAlias = StreamProgressEvent | StreamResultEvent | StreamBrainEvent | StreamTerminalEvent
"""Discriminated union of all ``RouterClient.stream_agent()`` event shapes.

Discriminant: ``event_type`` (``"progress"`` | ``"result"`` | ``"brain_event"`` | ``"done"`` | ``"error"``).
Use the ``is_*`` guards below to narrow a ``dict[str, Any]`` payload to the
concrete event type without cast.
"""


def is_progress_event(d: dict[str, Any]) -> TypeGuard[StreamProgressEvent]:
    """Narrow a stream payload to :class:`StreamProgressEvent`."""
    return d.get("event_type") == "progress"


def is_result_event(d: dict[str, Any]) -> TypeGuard[StreamResultEvent]:
    """Narrow a stream payload to :class:`StreamResultEvent`."""
    return d.get("event_type") == "result"


def is_brain_event(d: dict[str, Any]) -> TypeGuard[StreamBrainEvent]:
    """Narrow a stream payload to :class:`StreamBrainEvent`."""
    return d.get("event_type") == "brain_event"


def is_terminal_event(d: dict[str, Any]) -> TypeGuard[StreamTerminalEvent]:
    """Narrow a stream payload to :class:`StreamTerminalEvent`."""
    return d.get("event_type") in ("done", "error")


# ---- Brain trace responses ---------------------------------------------------


class TraceRecord(TypedDict, total=False):
    """Single agent execution trace from Brain."""

    id: str
    agent_id: str
    graph_name: str
    session_id: str
    user_id: str
    tool_calls: list[dict[str, Any]]
    token_usage: dict[str, Any]
    timing_ms: int
    security_flags: dict[str, Any]
    metadata: dict[str, Any]
    provenance: list[str]
    created_at: str


__all__ = [
    # Shield
    "ScanResult",
    "SecretResult",
    "PutSecretResult",
    "ListSecretsResult",
    "RotateSecretResult",
    "EncryptResult",
    "DecryptResult",
    "SessionTokenResult",
    "PublicKeyResult",
    "RotateKeyResult",
    "ShieldStatsResult",
    # Brain
    "GraphSearchResult",
    "EpisodeRecord",
    "EpisodeStatsResult",
    "DuckDBMatchResult",
    "TraceRecord",
    # Router
    "ExecuteAgentResult",
    "ExecuteNodeResult",
    "StreamEvent",
    "StreamProgressEvent",
    "StreamResultEvent",
    "StreamBrainEvent",
    "StreamTerminalEvent",
    "is_progress_event",
    "is_result_event",
    "is_brain_event",
    "is_terminal_event",
]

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

from typing import Any, TypedDict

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
    """Response from ``BrainClient.match_duckdb()``."""

    duckdb_matches: list[dict[str, Any]]
    duckdb_leftovers: list[dict[str, Any]]


# ---- Router responses --------------------------------------------------------


class ExecuteAgentResult(TypedDict, total=False):
    """Response from ``RouterClient.execute_agent()``."""

    response: str
    session_id: str
    metadata: dict[str, Any]


class ExecuteNodeResult(TypedDict, total=False):
    """Response from ``RouterClient.execute_node()``."""

    graph_name: str
    node_name: str
    state: dict[str, Any]


class StreamEvent(TypedDict, total=False):
    """Single event from ``RouterClient.stream_agent()``.

    ``event_type`` is one of ``progress``, ``result``, ``done``, ``error``.
    """

    event_type: str
    response: str
    session_id: str
    metadata: dict[str, Any]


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
    metadata: dict[str, Any]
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
]

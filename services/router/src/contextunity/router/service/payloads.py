"""Payload models for Router gRPC service.

All payloads follow the ContextUnit protocol pattern.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictPayloadModel(BaseModel):
    """Base model for Router payload contracts."""

    model_config = ConfigDict(extra="forbid")


class MessagePayload(StrictPayloadModel):
    """Message in conversation."""

    role: str = Field(..., description="Message role (user, assistant, system)")
    content: str = Field(..., description="Message content")


class ExecuteDispatcherPayload(StrictPayloadModel):
    """Payload for ExecuteDispatcher RPC.

    tenant_id is derived from the ContextToken (single point of truth).

    Request payload structure:
    {
        "messages": [{"role": "user", "content": "..."}],
        "session_id": "optional",
        "platform": "api",
        "max_iterations": 10,
        "metadata": {},
        "allowed_tools": ["tool1", "tool2"],  # Optional: restrict tool access
        "denied_tools": ["tool3"]  # Optional: blacklist specific tools
    }
    """

    messages: list[MessagePayload] = Field(..., description="List of messages")
    session_id: str = Field(default="default", description="Session identifier")
    platform: str = Field(default="grpc", description="Platform identifier")
    max_iterations: int = Field(default=10, ge=1, le=50, description="Maximum iterations")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
    allowed_tools: list[str] = Field(
        default_factory=list,
        description="List of allowed tool names. Empty list = all tools allowed. ['*'] = all tools.",
    )
    denied_tools: list[str] = Field(
        default_factory=list,
        description="List of denied tool names (blacklist). Takes precedence over allowed_tools.",
    )
    model_key: str | None = Field(
        default=None,
        description="LLM model key (e.g. 'openai/gpt-5-mini'). Uses Router default if not set.",
    )


class DispatcherResponsePayload(StrictPayloadModel):
    """Payload for dispatcher response.

    Response payload structure:
    {
        "messages": [...],
        "session_id": "...",
        "metadata": {
            "iteration": 1,
            "tools_used": [...],
            "cost": 0.001
        }
    }
    """

    messages: list[dict[str, Any]] = Field(..., description="Response messages")
    session_id: str = Field(..., description="Session identifier")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Execution metadata")


class StreamDispatcherEventPayload(StrictPayloadModel):
    """Payload for streaming dispatcher events.

    Event payload structure:
    {
        "event_type": "agent_start|tool_call|agent_end|error",
        "data": {...},
        "timestamp": "..."
    }
    """

    event_type: str = Field(..., description="Event type")
    data: dict[str, Any] = Field(..., description="Event data")
    timestamp: str | None = Field(None, description="Event timestamp")


class ExecuteAgentPayload(StrictPayloadModel):
    """Payload for ExecuteAgent RPC.

    Execute a specific named graph/agent.
    tenant_id is derived from the ContextToken (single point of truth).

    Request payload structure:
    {
        "agent_id": "nszu_analyst",  # Graph name
        "input": {"messages": [...]},
        "config": {"configurable": {...}}
    }
    """

    agent_id: str = Field(..., description="Agent/Graph identifier")
    input: dict[str, Any] = Field(..., description="Input state for the graph")
    config: dict[str, Any] = Field(default_factory=dict, description="Runtime configuration")


class ExecuteNodePayload(StrictPayloadModel):
    """Payload for ExecuteNode RPC.

    Execute a single isolated node within a compiled graph.
    tenant_id is derived from ContextToken.

    Request payload structure:
    {
        "graph_name": "retrieval_augmented",
        "node_name": "router_generate",
        "state": {"messages": [...]},
        "config_overrides": {"configurable": {...}}
    }
    """

    graph_name: str = Field(..., description="Compiled graph identifier")
    node_name: str = Field(..., description="Node to execute within the graph")
    state: dict[str, Any] = Field(..., description="Input state for the node")
    config_overrides: dict[str, Any] = Field(
        default_factory=dict, description="Optional per-call config"
    )


class ToolConfig(StrictPayloadModel):
    """Configuration for a project tool to register in Router.

    The ``config`` dict carries type-specific settings.
    For ``type="sql"``, expected keys:
        database_url, schema_description, read_only, max_rows, statement_timeout_ms

    Security: ``extra='forbid'`` prevents payload injection via unexpected fields.
    """

    name: str = Field(..., min_length=1, max_length=128, description="Unique tool name")
    type: Literal["sql", "search", "custom"] = Field(..., description="Tool type")
    description: str = Field(
        default="", max_length=1024, description="Human-readable tool description"
    )
    config: dict[str, Any] = Field(default_factory=dict, description="Type-specific config")


class FederatedToolBinding(StrictPayloadModel):
    """Binding declaration for a federated BiDi tool."""

    handler: str = Field(..., description="Project-side tool handler path or identifier")


class GraphConfig(StrictPayloadModel):
    """Graph configuration for a project.

    v1alpha runtime supports template graphs and custom manifests.
    Use ``template='yaml:<name>'`` for YAML template routing or
    ``template='custom'`` for dynamic graph manifests.

    Security: ``extra='forbid'`` prevents payload injection.
    """

    name: str = Field(
        ..., min_length=1, max_length=128, description="Graph name (used as registry key)"
    )
    template: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Template name: built-in (e.g. 'sql_analytics'), yaml ('yaml:rag_retrieval'), or 'custom'.",
    )
    config: dict[str, Any] = Field(
        default_factory=dict, description="Configuration injected to nodes matching their keys."
    )
    overrides: dict[str, dict[str, Any]] | None = Field(
        None,
        description="Per-node override map used natively for templates.",
    )
    federated_tools: dict[str, FederatedToolBinding] | None = Field(
        None,
        description="Scoped federated tool handlers bound to this graph.",
    )
    nodes: list[dict[str, Any]] | None = Field(
        None, description="Declarative graph nodes (for template='custom')"
    )
    edges: list[dict[str, Any]] | None = Field(
        None, description="Declarative graph edges (for template='custom')"
    )


class GraphEntry(StrictPayloadModel):
    """Declarative definition of a graph execution context.

    Used inside the multi-graph manifest (router.graph map).
    """

    id: str | None = Field(None, max_length=128, description="Graph ID from manifest")
    template: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Template name: built-in (e.g. 'sql_analytics'), yaml ('yaml:rag_retrieval'), or 'custom'.",
    )
    overrides: dict[str, dict[str, Any]] | None = Field(
        None,
        description="Per-node override dict for yaml templates.",
    )
    federated_tools: dict[str, FederatedToolBinding] = Field(
        default_factory=dict,
        description="Scoped federated tool handlers specifically bound to this graph.",
    )
    config_ref: str | None = Field(
        None,
        max_length=256,
        pattern=r"^[a-zA-Z0-9_/.\-]+$",
        description="Reference to external config file",
    )
    config: dict[str, Any] = Field(
        default_factory=dict, description="Configuration injected to nodes"
    )
    router_callbacks: list[str] | None = Field(
        None, description="Nodes allowed to be called directly"
    )
    nodes: list[dict[str, Any]] | None = Field(None, description="Declarative graph nodes")
    edges: list[dict[str, Any]] | None = Field(None, description="Declarative graph edges")


class RegisterManifestPayload(StrictPayloadModel):
    """Payload for RegisterManifest RPC.

    Expects a pre-compiled bundle from ArtifactGenerator (contextunity.core.manifest).
    Bundle is compiled project-side with secrets resolved from project's os.environ.

    Security: ``extra='forbid'`` prevents payload injection.
    ``bundle`` MUST NOT contain ``project_secret`` — secrets are resolved from env.

    ::

        {
            "bundle": {
                "project_id": "my-project",
                "tenant_id": "my-project",
                "default_graph": "main",
                "graph": {
                    "main": {"template": "yaml:retrieval_augmented"},
                    "gardener": {"template": "yaml:gardener"}
                },
                "tools": [...],
                "policy": {...},
                "secrets": {"openai": "sk-..."}  // present when Shield unavailable
            },
            "hash": "a1b2c3d4..."
        }
    """

    bundle: dict[str, Any] | None = Field(None, description="Pre-compiled registration bundle")
    hash: str | None = Field(None, description="Optional hash for idempotent validation")


__all__ = [
    "MessagePayload",
    "ExecuteDispatcherPayload",
    "DispatcherResponsePayload",
    "StreamDispatcherEventPayload",
    "ExecuteAgentPayload",
    "ExecuteNodePayload",
    "ToolConfig",
    "GraphConfig",
    "GraphEntry",
    "FederatedToolBinding",
    "RegisterManifestPayload",
]

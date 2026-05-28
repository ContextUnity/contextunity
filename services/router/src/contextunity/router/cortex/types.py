"""Cortex-wide shared types.

Types used across the entire cortex pipeline — compiler, dispatcher,
subagents, platform tools, and security nodes. Graph-specific state
definitions live in their respective modules (e.g. ``dispatcher_agent/types.py``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, NotRequired, Protocol, TypeVar, Union

from contextunity.core import ContextToken
from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from .compiler.types import ProjectManifest

# -- Reducers ------------------------------------------------------------------


def _merge_dicts(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Shallow-merge two dictionaries into a new one.

    This function acts as a LangGraph state reducer for merging partial dictionary
    updates (such as ``dynamic`` or ``intermediate_results``) during node transitions.

    Args:
        a: The existing dictionary.
        b: The new dictionary containing updates.

    Returns:
        A new dictionary containing the shallow-merged keys and values from both inputs,
        with values from ``b`` overriding those in ``a`` in case of overlap.
    """
    return {**a, **b}


# -- Base graph state ----------------------------------------------------------


class BaseGraphStateUpdate(TypedDict, total=False):
    """Minimal state update contract shared by all cortex graphs.

    Every graph-specific state update (DispatcherStateUpdate,
    SqlAnalyticsStateUpdate, etc.) should inherit from this so that
    ``make_secure_node`` and shared infrastructure can operate on
    any graph type.
    """

    messages: Annotated[Sequence[BaseMessage], add_messages]
    metadata: ExecutionMetadata
    tenant_id: str
    session_id: str
    platform: str
    access_token: ContextToken
    iteration: int
    max_iterations: int
    allowed_tools: list[str]
    denied_tools: list[str]
    trace_id: str | None
    _start_ts: float

    # Token injected by secure_node for platform tool access
    __token__: ContextToken

    # Shared output fields — written by all executor types
    final_output: dict[str, Any]
    structured_output: NodeOutput
    intermediate_results: Annotated[NodeResultMap, _merge_dicts]
    _last_node: str
    _raw_output: str
    dynamic: Annotated[dict[str, Any], _merge_dicts]


class GraphState(TypedDict):
    """Minimal full state contract shared by all cortex graphs.

    Required fields that ``make_secure_node``, telemetry, and tracing
    expect from every graph state.
    """

    messages: Annotated[Sequence[BaseMessage], add_messages]
    metadata: ExecutionMetadata
    tenant_id: str
    session_id: str
    platform: str
    access_token: ContextToken
    iteration: int
    max_iterations: int
    allowed_tools: list[str]
    denied_tools: list[str]
    trace_id: str | None
    _start_ts: float

    # Injected by secure_node — not present at graph construction time
    __token__: NotRequired[ContextToken]

    # Shared output fields — written by all executor types
    final_output: dict[str, Any]
    structured_output: NodeOutput
    intermediate_results: Annotated[NodeResultMap, _merge_dicts]
    _last_node: str
    _raw_output: str
    dynamic: Annotated[dict[str, Any], _merge_dicts]


_StateT = TypeVar("_StateT", bound=GraphState)


class CortexGraph(StateGraph[_StateT]):
    """StateGraph subclass bound to ``GraphState``.

    Inheriting from ``StateGraph[GraphState]`` satisfies ty's
    ``TypedDictLikeV1`` protocol bound structurally, which enables
    clean ``add_node`` calls without any suppression directives.

    Args:
        state_type: The TypedDict schema for this graph.
                    Defaults to ``GraphState``; pass a subclass
                    (e.g. ``DispatcherState``) for domain-specific graphs.
    """

    def __init__(self, state_type: type[_StateT]) -> None:
        """Delegate to ``StateGraph`` using *state_type*."""
        super().__init__(state_type)


# -- Taxonomy / Ontology JSON schemas ------------------------------------------


class TaxonomyCategoryData(TypedDict, total=False):
    """Single category entry in taxonomy.json."""

    keywords: list[str]


class TaxonomyData(TypedDict, total=False):
    """Schema of taxonomy.json."""

    categories: dict[str, TaxonomyCategoryData]
    canonical_map: dict[str, str]


class OntologyRelations(TypedDict, total=False):
    """Relations section of ontology.json."""

    runtime_fact_labels: list[str]


class OntologyData(TypedDict, total=False):
    """Schema of ontology.json."""

    relations: OntologyRelations


class TokenInfoDict(TypedDict, total=False):
    """Metadata dictionary for tracking token access usage in traces."""

    token_id: str
    tenant_id: str
    owner: str
    user_id: str
    agent_id: str
    user_namespace: str
    permissions: list[str]
    allowed_tenants: list[str]


StateUpdate = dict[str, object]
"""Partial graph state update returned by node executors.

A plain dict because executors write to dynamic keys resolved from
manifest config (e.g. ``state_output_key``). LangGraph merges this
into the full state via its reducer logic.
"""

JsonMetadata = dict[str, object]
"""Arbitrary JSON-like metadata passed to/from Brain SDK operations.

Used for search filters, upsert metadata schemas, and blackboard content.
"""


class NodeFunc(Protocol):
    """Protocol for graph node executor functions.

    Using a Protocol instead of ``Callable`` avoids positional-only argument
    resolution in Pyright, which perfectly satisfies LangGraph's node bounds.
    """

    async def __call__(self, state: GraphState, config: RunnableConfig) -> StateUpdate:
        """Execute the node logic within the LangGraph pipeline.

        Args:
            state: The current full state of the graph.
            config: LangChain runtime configuration containing callbacks, tags, metadata, etc.

        Returns:
            A partial state update dictionary containing fields to merge into the graph state.
        """
        ...


# -- Dynamic graph output types ------------------------------------------------

NodeOutput = str | dict[str, object] | object
"""Single node output — text, parsed structure, or arbitrary LLM result."""

NodeResultMap = dict[str, NodeOutput]
"""Accumulated results keyed by node name."""


# -- Message types -------------------------------------------------------------


class MessageDict(TypedDict, total=False):
    """Dict-format message input (alternative to BaseMessage)."""

    role: str
    content: str


# -- Tenant project configuration ----------------------------------------------


class TenantProjectConfig(ProjectManifest, total=False):
    """Runtime project configuration stored per tenant after manifest registration.

    Extends :class:`ProjectManifest` with registration-specific fields.
    At runtime, the dict contains both manifest fields (model, config,
    nodes, services, edges) and registration state (policy, tools, graph).
    """

    policy: dict[str, object]  # nested policy schema (models, langfuse, etc.)
    tools: list[str]
    graph: dict[str, str]
    planner_prompt: str


class ExecutionMetadata(TypedDict, total=False):
    """Metadata passed from client request for execution and observability."""

    langfuse_enabled: bool | str
    langfuse_project_id: str
    langfuse_secret_key: str
    langfuse_public_key: str
    langfuse_host: str
    agent_id: str
    graph_name: str
    model_key: str
    system_prompt: str
    project_config: TenantProjectConfig


# -- Security types ------------------------------------------------------------


class SecurityFlag(TypedDict, total=False):
    """Event emitted by security_guard_node when a tool call is intercepted."""

    event: str
    tool: str


class BlockedToolCall(TypedDict):
    """A tool call that was denied by the security guard."""

    tool: str
    reason: str
    tool_call_id: str | None


class ConfirmToolCall(TypedDict):
    """A tool call that requires human-in-the-loop confirmation."""

    tool: str
    tool_call_id: str | None
    risk: str
    reason: str


__all__ = [
    "BaseGraphStateUpdate",
    "BlockedToolCall",
    "ConfirmToolCall",
    "CortexGraph",
    "ExecutionMetadata",
    "GraphState",
    "JsonMetadata",
    "MessageDict",
    "NodeFunc",
    "NodeOutput",
    "NodeResultMap",
    "SecurityFlag",
    "StateUpdate",
    "TenantProjectConfig",
]
# ── Telemetry Event Schemas ──────────────────────────────────────

# JSON-serializable telemetry payload — structured data for observability.
TelemetryValue = Union[
    str, int, float, bool, None, dict[str, "TelemetryValue"], list["TelemetryValue"]
]


class LLMUsageData(TypedDict, total=False):
    """Token counts, cost estimate, and model identifier attached to ``llm_end`` telemetry events."""

    model: str
    result: str
    input_tokens: int
    output_tokens: int
    total_cost: float
    estimated: bool


class ToolErrorData(TypedDict, total=False):
    """Error details attached to ``tool_error`` telemetry events with retry eligibility flag."""

    message: str
    details: str
    code: str
    retryable: bool


class ToolTelemetryPayload(TypedDict, total=False):
    """Full tool invocation record: status, timing, binding provenance, and result/error payload."""

    status: str
    duration_ms: int
    tool_kind: str
    tool_binding: str
    handler: str
    source: str
    toolkit: str | None
    args: object
    result: object
    error: ToolErrorData | None


class LLMStartEventData(TypedDict, total=False):
    """Model identifier and prompt version sent with ``llm_start`` telemetry events."""

    model: str
    args: str
    prompt_version: str | None


class ToolTelemetryData(TypedDict, total=False):
    """Aggregated tool execution metrics written to trace spans — timing, provenance, and outcome."""

    status: str
    duration_ms: float
    tool_kind: str
    tool_binding: str
    handler: str
    source: str
    toolkit: str
    args: dict[str, str | int | float | bool | None]
    result: TelemetryValue
    error: TelemetryValue


class NodeEventData(TypedDict, total=False):
    """Payload for ``node_start`` / ``node_end`` events identifying the executing node."""

    node: str
    event: str


class TokenEventData(TypedDict, total=False):
    """Payload for incremental ``token`` events carrying streamed LLM output chunks."""

    content: str

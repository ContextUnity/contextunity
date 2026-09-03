"""Shared graph state contracts and reducers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, NotRequired, TypeGuard

from contextunity.core import ContextToken
from contextunity.core.types import is_object_dict, is_object_list
from langchain_core.messages import BaseMessage
from langgraph.graph.message import Messages, add_messages
from typing_extensions import TypedDict

from contextunity.router.cortex.task_dag import CoordinationFrame

from .project import ExecutionMetadata

# -- Reducers ------------------------------------------------------------------


def _merge_dicts(a: dict[str, object], b: dict[str, object]) -> dict[str, object]:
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


GRAPH_MERGE_DICT_KEYS: frozenset[str] = frozenset({"intermediate_results", "dynamic"})


def _merge_token_usage(left: object, right: object) -> dict[str, object]:
    """Reducer for ``_token_usage`` — node updates carry the full accumulated total."""
    if is_object_dict(right) and right:
        return dict(right)
    if is_object_dict(left):
        return dict(left)
    return {}


def _merge_coordination_frame(left: object, right: object) -> CoordinationFrame:
    """Merge closed branch frames without permitting slot conflicts or raw state."""
    from contextunity.router.cortex.task_dag import TaskDagLifecycleError

    if not isinstance(right, CoordinationFrame):
        raise TaskDagLifecycleError("Task-DAG reducer received an invalid coordination frame")
    if left is None:
        return right
    if not isinstance(left, CoordinationFrame):
        raise TaskDagLifecycleError("Task-DAG reducer received an invalid prior coordination frame")
    if (
        left.dag_id != right.dag_id
        or left.group_id != right.group_id
        or left.run_id != right.run_id
        or left.tenant_id != right.tenant_id
        or left.expected_slots != right.expected_slots
    ):
        raise TaskDagLifecycleError("Task-DAG reducer received incompatible coordination frames")
    merged = left
    for contribution in right.contributions:
        merged = merged.add(contribution)
    return merged


def _coerce_messages(raw: object) -> list[BaseMessage]:
    if not is_object_list(raw):
        return []
    return [item for item in raw if isinstance(item, BaseMessage)]


def _is_string_key(key: object) -> bool:
    """Check a graph-state mapping key without constraining its value type."""
    return isinstance(key, str)


def is_graph_state(value: object) -> TypeGuard[GraphState]:
    """Return whether a value is a shallow mutable string-keyed graph-state dictionary.

    This representation guard does not validate required ``GraphState`` fields,
    nested values, or reducer-specific values. Graph state remains open and may
    be partial while LangGraph is assembling a run.
    """
    return is_object_dict(value) and all(_is_string_key(key) for key in value)


def require_graph_state(value: object) -> GraphState:
    """Return a mutable graph-state dictionary or fail closed at a runtime boundary.

    The accepted dictionary is returned unchanged. This checks only the shallow
    mutable string-keyed representation, not complete ``GraphState`` fields or
    nested values.

    Raises:
        TypeError: If ``value`` is not a mutable string-keyed object dictionary.
    """
    if not is_graph_state(value):
        raise TypeError("LangGraph node state must be a mutable string-keyed object dictionary")
    return value


def _is_langgraph_messages(messages: list[BaseMessage]) -> TypeGuard[Messages]:
    """``Messages`` is a LangGraph alias for sequences of message-like objects."""
    return bool(messages) or not messages


def _merge_langgraph_messages(
    left: list[BaseMessage],
    right: list[BaseMessage],
) -> list[BaseMessage]:
    """Apply LangGraph ``add_messages`` and return a typed message list."""
    if not _is_langgraph_messages(left) or not _is_langgraph_messages(right):
        return _coerce_messages(right or left)
    merged_raw: object = add_messages(left, right)
    return _coerce_messages(merged_raw)


def merge_graph_state_update(
    accumulated: dict[str, object],
    update: dict[str, object],
) -> dict[str, object]:
    """Apply a node state update using the same reducers as compiled LangGraph state.

    ``StreamAgent`` reconstructs final graph state from ``astream_events`` node
    outputs. Plain ``dict.update`` drops accumulated ``intermediate_results`` keys
    because each node emits a partial map for that channel.
    """
    merged = dict(accumulated)
    for key, value in update.items():
        if key in GRAPH_MERGE_DICT_KEYS:
            existing = merged.get(key)
            left = existing if is_object_dict(existing) else {}
            right = value if is_object_dict(value) else {}
            merged[key] = _merge_dicts(left, right)
        elif key == "messages":
            left_msgs = _coerce_messages(merged.get("messages"))
            right_msgs = _coerce_messages(value)
            if right_msgs:
                merged[key] = _merge_langgraph_messages(left_msgs, right_msgs)
            elif left_msgs:
                merged[key] = left_msgs
            else:
                merged[key] = []
        else:
            merged[key] = value
    return merged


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
    final_output: dict[str, object]
    structured_output: NodeOutput
    intermediate_results: Annotated[NodeResultMap, _merge_dicts]
    _last_node: str
    _raw_output: str
    dynamic: Annotated[dict[str, object], _merge_dicts]
    _token_usage: Annotated[dict[str, object], _merge_token_usage]
    coordination_frame: Annotated[CoordinationFrame, _merge_coordination_frame]
    model_key: str
    rlm_prompt: str
    rlm_data: dict[str, object]
    rlm_result: str
    rlm_usage: dict[str, int]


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
    final_output: dict[str, object]
    structured_output: NodeOutput
    intermediate_results: Annotated[NodeResultMap, _merge_dicts]
    _last_node: str
    _raw_output: str
    dynamic: Annotated[dict[str, object], _merge_dicts]
    model_key: NotRequired[str]
    rlm_prompt: NotRequired[str]
    rlm_data: NotRequired[dict[str, object]]
    rlm_result: NotRequired[str]
    rlm_usage: NotRequired[dict[str, int]]

    # Accumulated LLM token totals (merged by acc_tokens in node executors).
    _token_usage: NotRequired[Annotated[dict[str, object], _merge_token_usage]]
    coordination_frame: NotRequired[Annotated[CoordinationFrame, _merge_coordination_frame]]

    # Written by the auto-injected _memory_load / _memory_synapse_query
    # nodes (config.memory.inject: true) — separate keys per Brain namespace
    # (BrainCell facts/conversation_records vs. BrainSynapse rows), not reducer-merged
    # since exactly one of each node runs per graph.
    memory: NotRequired[dict[str, object]]
    memory_synapses: NotRequired[dict[str, object]]


StateUpdate = dict[str, object]
"""Partial graph state update returned by node executors.

A plain dict because executors write to dynamic keys resolved from
manifest config (e.g. ``state_output_key``). LangGraph merges this
into the full state via its reducer logic.
"""


# -- Dynamic graph output types ------------------------------------------------

NodeOutput = str | dict[str, object] | object
"""Single node output — text, parsed structure, or arbitrary LLM result."""

NodeResultMap = dict[str, NodeOutput]
"""Accumulated results keyed by node name."""


__all__ = [
    "GRAPH_MERGE_DICT_KEYS",
    "BaseGraphStateUpdate",
    "GraphState",
    "NodeOutput",
    "NodeResultMap",
    "StateUpdate",
    "_coerce_messages",
    "_is_langgraph_messages",
    "_merge_dicts",
    "_merge_langgraph_messages",
    "_merge_coordination_frame",
    "_merge_token_usage",
    "is_graph_state",
    "merge_graph_state_update",
    "require_graph_state",
]

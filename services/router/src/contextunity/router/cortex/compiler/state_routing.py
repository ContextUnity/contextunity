"""State Routing for the Graph Compiler.

Provides helpers for node executors to read/write state via configurable keys
instead of hardcoded CustomGraphState fields.

State layout:
    state["dynamic"][key] — flexible node I/O (new)
    state["messages"]     — LLM conversation history (legacy, kept for reducer)
    state["final_output"] — graph final output (legacy)

Priority for reads: dynamic[key] → state[key] → default
"""

from __future__ import annotations

from typing import Any

# Legacy top-level keys that bypass the dynamic bucket
_LEGACY_STATE_KEYS: frozenset[str] = frozenset(
    {"messages", "final_output", "intermediate_results", "tenant_id", "_last_node"}
)


def read_state_input(
    state: dict[str, Any],
    key: str,
    *,
    default: Any = None,
) -> Any:
    """Read a single value from state via configurable key.

    Resolution order:
        1. state["dynamic"][key] (if dynamic exists and has the key)
        2. state[key] (top-level fallback for legacy keys)
        3. default

    Args:
        state: LangGraph state dict.
        key: The state key to read.
        default: Value to return if key is not found anywhere.

    Returns:
        The value from state, or default.
    """
    dynamic = state.get("dynamic") or {}
    if key in dynamic:
        return dynamic[key]

    if key in state:
        return state[key]

    return default


def read_state_input_mapping(
    state: dict[str, Any],
    mapping: dict[str, str],
) -> dict[str, Any]:
    """Read multiple keys from state via a mapping.

    Each entry maps: logical_name → state_key.
    E.g. {"query": "user_query", "context": "retrieved_docs"}
    → {"query": state["dynamic"]["user_query"], "context": state["dynamic"]["retrieved_docs"]}

    Missing keys get None.
    """
    result: dict[str, Any] = {}
    for logical_name, state_key in mapping.items():
        result[logical_name] = read_state_input(state, state_key)
    return result


def write_state_output(
    output_key: str,
    value: Any,
    *,
    append: bool = False,
    legacy_keys: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Build a LangGraph state update dict for the given output key.

    Args:
        output_key: Where to write the value.
        value: The value to write.
        append: If True, wrap value in list for append semantics.
        legacy_keys: Keys that should be written to top-level instead of
                     dynamic. Defaults to _LEGACY_STATE_KEYS.

    Returns:
        State update dict suitable for returning from a LangGraph node.
    """
    keys = legacy_keys if legacy_keys is not None else _LEGACY_STATE_KEYS
    actual_value = [value] if append else value

    # Legacy keys go top-level for backward compat
    if output_key in keys:
        return {output_key: actual_value}

    # Everything else goes into dynamic bucket
    return {"dynamic": {output_key: actual_value}}


def resolve_input_for_node(
    state: dict[str, Any],
    config: dict[str, Any],
) -> Any:
    """Combined input resolution for node executors.

    If config has state_input_mapping → returns dict of mapped values.
    Else uses state_input_key (default: "messages") → returns single value.
    """
    mapping = config.get("state_input_mapping")
    if mapping:
        return read_state_input_mapping(state, mapping)

    input_key = config.get("state_input_key", "messages")
    return read_state_input(state, input_key, default=[])


__all__ = [
    "read_state_input",
    "read_state_input_mapping",
    "write_state_output",
    "resolve_input_for_node",
]

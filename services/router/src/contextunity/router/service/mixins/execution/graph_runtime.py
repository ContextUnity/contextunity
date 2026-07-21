"""Graph input extraction and invocation helpers."""

from __future__ import annotations

import inspect
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

from contextunity.core.types import is_object_dict, is_object_list

from contextunity.router.cortex.types import extract_message_content, extract_message_role
from contextunity.router.service.mixins.execution.types import GraphInput, RunnableGraph


def extract_last_user_msg(input_data: GraphInput) -> str:
    """Extract the last user message from execution input."""
    messages_raw = input_data.get("messages")
    if is_object_list(messages_raw):
        for message in reversed(messages_raw):
            role = extract_message_role(message)
            if role == "user":
                content = extract_message_content(message)
                if content:
                    return content
    input_value = input_data.get("input")
    if isinstance(input_value, str):
        return input_value
    return ""


_GRAPH_STATE_KEYS = frozenset(
    {
        "final_output",
        "intermediate_results",
        "messages",
        "dynamic",
        "_steps",
        "_last_node",
        "_raw_output",
        "structured_output",
    }
)


def extract_state_update_from_chain_output(output: object) -> dict[str, object]:
    """Normalize ``on_chain_end`` output into a LangGraph state update dict.

    Uses ``is_object_dict`` — not ``is_json_dict`` — because node outputs may
    contain SQL row values (``datetime``, ``Decimal``, …) that are struct-sanitized
    later at the gRPC boundary.
    """
    if not is_object_dict(output):
        return {}
    update_raw = output.get("update")
    if is_object_dict(update_raw):
        return {str(key): value for key, value in update_raw.items()}
    if len(output) == 1:
        sole_key = next(iter(output))
        sole_val = output[sole_key]
        if is_object_dict(sole_val):
            if _GRAPH_STATE_KEYS.intersection(sole_val.keys()):
                return {str(key): value for key, value in sole_val.items()}
    return {str(key): value for key, value in output.items()}


async def invoke_graph(
    graph: RunnableGraph,
    execution_input: GraphInput,
    *,
    run_config: RunnableConfig,
) -> object:
    """Call ``graph.ainvoke`` when the resolved registry object is a compiled graph."""
    result = graph.ainvoke(execution_input, config=run_config)
    if inspect.isawaitable(result):
        return await result
    return result


async def iter_graph_events(
    graph: RunnableGraph,
    execution_input: GraphInput,
    *,
    run_config: RunnableConfig,
) -> AsyncIterator[dict[str, object]]:
    """Stream LangGraph events from a resolved registry graph."""
    async for raw_event in graph.astream_events(execution_input, config=run_config, version="v2"):
        yield raw_event


__all__ = [
    "extract_last_user_msg",
    "extract_state_update_from_chain_output",
    "invoke_graph",
    "iter_graph_events",
]

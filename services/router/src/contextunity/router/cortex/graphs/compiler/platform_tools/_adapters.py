"""Adapter functions mapping platform state to specific domain logic signatures."""

from __future__ import annotations

from typing import Any

from contextunity.router.cortex.graphs.compiler.platform_tools import no_results, visualize
from contextunity.router.cortex.graphs.compiler.platform_tools.sql import (
    executor as sql_executor,
)
from contextunity.router.cortex.graphs.compiler.platform_tools.sql import (
    planner as sql_planner,
)
from contextunity.router.cortex.graphs.compiler.platform_tools.sql import (
    verifier as sql_verifier,
)


async def no_results_adapter(state: dict[str, Any]) -> dict[str, Any]:
    """Adapt no_results_response (AIMessage) → dict for platform tool contract."""
    from contextunity.router.cortex.utils.messages import format_conversation_history

    result_msg = await no_results.no_results_response(
        user_query=str(state.get("user_query", "")),
        conversation_history=format_conversation_history(state.get("messages", [])),
        state=state,
        prompt_override=str(state.get("no_results_prompt") or ""),
    )
    return {
        "messages": [result_msg],
        "citations": [],
        "generation_complete": True,
        "should_retrieve": False,
    }


async def sql_plan_adapter(state: dict[str, Any]) -> dict[str, Any]:
    """Platform wrapper for sql planner factory."""
    node = sql_planner.make_planner_node(
        planner_prompt=state.get("planner_prompt", "You are a helpful analyst."),
        default_model_key=state.get("model_key"),
        pii_masking=state.get("pii_masking", False),
        anonymize_tool=None,
        deanonymize_tool=None,
    )
    result = await node(state, {})
    return dict(result) if result else {}


async def sql_execute_adapter(state: dict[str, Any]) -> dict[str, Any]:
    """Platform wrapper for sql execute factory."""
    node = sql_executor.make_execute_node(sql_tool=None, tool_names=[])
    result = await node(state, {})
    return dict(result) if result else {}


async def sql_verify_adapter(state: dict[str, Any]) -> dict[str, Any]:
    """Platform wrapper for sql verifier factory."""
    node = sql_verifier.make_verifier_node(
        verifier_prompt=state.get("verifier_prompt", ""),
        default_model_key=state.get("model_key"),
        pii_masking=False,
        anonymize_tool=None,
        deanonymize_tool=None,
    )
    result = await node(state, {})
    return dict(result) if result else {}


async def sql_visualize_adapter(state: dict[str, Any]) -> dict[str, Any]:
    """Platform wrapper for sql visualize factory."""
    node = visualize.make_visualizer_node(
        visualizer_prompt=state.get("visualizer_prompt", ""),
        default_model_key=state.get("model_key"),
        pii_masking=False,
        anonymize_tool=None,
        deanonymize_tool=None,
    )
    result = await node(state, {})
    return dict(result) if result else {}


__all__ = [
    "no_results_adapter",
    "sql_execute_adapter",
    "sql_plan_adapter",
    "sql_verify_adapter",
    "sql_visualize_adapter",
]

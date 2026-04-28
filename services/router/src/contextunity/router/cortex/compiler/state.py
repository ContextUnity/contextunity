"""Compiled graph state and conditional routing helpers."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


def _merge_dicts(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Shallow merge reducer for intermediate results."""
    return {**a, **b}


class CustomGraphState(TypedDict):
    """Generic state for compiled local/template graphs."""

    tenant_id: str
    metadata: dict[str, Any]
    messages: Annotated[list[Any], operator.add]
    intermediate_results: Annotated[dict[str, Any], _merge_dicts]
    final_output: dict[str, Any]
    _last_node: str
    dynamic: dict[str, Any]


def create_condition(condition_key: str, cond_map: dict[str, str] | None = None):
    """Create a LangGraph condition resolver for final_output keys."""

    def _condition_func(state: CustomGraphState) -> Any:
        final = state.get("final_output")
        val = final.get(condition_key) if isinstance(final, dict) else None

        if val == "selected_sources_fanout":
            from langgraph.types import Send

            selected = state.get("selected_sources") or state.get("intermediate_results", {}).get(
                "selected_sources", []
            )
            config = state.get("config") or state.get("intermediate_results", {}).get("config", {})
            data_sources = config.get("data_sources", [])

            from contextunity.router.cortex.compiler.template_loader import DataSourceDefinition

            ds_type_map = {}
            for ds in data_sources:
                if isinstance(ds, dict):
                    try:
                        validated_ds = DataSourceDefinition.model_validate(ds)
                        ds_type_map[validated_ds.binding] = validated_ds.type
                    except Exception as exc:
                        logger.warning(
                            "Invalid data source skipped in fan-out: %s | error: %s",
                            ds,
                            exc,
                        )

            sends = []
            for src in selected:
                ds_type = ds_type_map.get(src, "vector")
                target_node = cond_map.get(ds_type) if cond_map else None
                if target_node:
                    sends.append(Send(target_node, {"__source_binding__": src}))

            return sends if sends else "no_results"

        if isinstance(val, bool):
            resolved: str | None = str(val).lower()
        elif val is not None:
            resolved = str(val)
        else:
            resolved = None

        if cond_map and resolved and resolved in cond_map:
            return resolved

        if cond_map:
            fallback = (
                "default"
                if "default" in cond_map
                else "success"
                if "success" in cond_map
                else list(cond_map.keys())[-1]
            )
            logger.warning(
                "Condition '%s' resolved to '%s' which is not in condition_map %s. "
                "Falling back to '%s'.",
                condition_key,
                resolved,
                list(cond_map.keys()),
                fallback,
            )
            return fallback

        return resolved or "default"

    return _condition_func


__all__ = ["CustomGraphState", "create_condition"]

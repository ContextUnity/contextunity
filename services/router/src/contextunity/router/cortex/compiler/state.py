"""Compiled graph state and conditional routing helpers."""

from __future__ import annotations

from collections.abc import Callable

from contextunity.core import get_contextunit_logger
from contextunity.core.types import is_object_dict, is_object_list
from langgraph.types import Send

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.cortex.task_dag import FanoutTopology
from contextunity.router.cortex.types import GraphState

logger = get_contextunit_logger(__name__)

# -- Condition return type -----------------------------------------------------

ConditionResult = str | list[Send]
"""Resolved routing target: a single node name or a fan-out list of Sends."""


def compile_fanout_topology(
    *,
    condition_key: str,
    cond_map: dict[str, str],
    manifest: object,
) -> FanoutTopology | None:
    """Compile declared source bindings once; runtime may only select its subset."""
    if not is_object_dict(manifest):
        return None
    config = manifest.get("config")
    raw_sources = config.get("data_sources") if is_object_dict(config) else None
    # ``build_from_template`` places compiled data sources at the manifest
    # root while also creating ``config.memory``. Prefer an explicit nested
    # source list, but never let an unrelated nested config hide the compiler
    # declared top-level topology.
    if not is_object_list(raw_sources):
        raw_sources = manifest.get("data_sources")
    if not is_object_list(raw_sources) or not raw_sources:
        return None
    from contextunity.router.cortex.compiler.template_loader import DataSourceDefinition
    from contextunity.router.cortex.task_dag import FanoutSlot

    # Most conditional edges are not source fan-outs. They see the manifest's
    # shared data-source declaration but have no matching source route.
    # Compile only the edge that actually owns at least one declared source;
    # once activated, every source must have a closed route.
    sources: list[DataSourceDefinition] = []
    for raw_source in raw_sources:
        if not is_object_dict(raw_source):
            raise RouterGraphBuilderError("fan-out data source must be an object")
        try:
            sources.append(DataSourceDefinition.model_validate(raw_source))
        except ValueError as exc:
            raise RouterGraphBuilderError("fan-out data source is invalid") from exc
    if not any(source.type in cond_map for source in sources):
        return None
    slots: list[FanoutSlot] = []
    for source in sources:
        target_node = cond_map.get(source.type)
        if target_node is None:
            raise RouterGraphBuilderError(
                f"fan-out source type {source.type!r} has no declared route"
            )
        slots.append(FanoutSlot(slot_id=source.binding, target_node=target_node))
    return FanoutTopology(group_id=f"fanout:{condition_key}", slots=tuple(slots))


# -- Condition routing ---------------------------------------------------------


def create_condition(
    condition_key: str,
    cond_map: dict[str, str] | None = None,
    *,
    fanout_topology: FanoutTopology | None = None,
) -> Callable[[GraphState], ConditionResult]:
    """Build a LangGraph conditional edge resolver that reads ``final_output[condition_key]``.

    Supports two routing modes:

    1. **Fan-out** — when the resolved value is ``"selected_sources_fanout"``,
       emit a ``Send()`` per selected data source, routing each to the node
       matching its source type (vector/sql/web) in *cond_map*.
    2. **Scalar** — match the resolved value against *cond_map* keys.  Booleans
       are lowercased (``"true"``/``"false"``).

    Fallback cascade when the resolved value is missing or not in *cond_map*:
    ``"default"`` → ``"success"`` → last key in *cond_map*.
    """

    def _condition_func(state: GraphState) -> ConditionResult:
        final = state.get("final_output")
        val = final.get(condition_key) if is_object_dict(final) else None

        if val == "selected_sources_fanout":
            ir = state.get("intermediate_results", {})
            raw_selected = state.get("selected_sources") or ir.get("selected_sources")
            selected = (
                tuple(source for source in raw_selected if isinstance(source, str))
                if is_object_list(raw_selected)
                else ()
            )

            from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
                get_active_runtime_evidence_identity,
                task_dag_lifecycle_enabled,
            )

            dag_identity = None
            if task_dag_lifecycle_enabled():
                dag_identity = get_active_runtime_evidence_identity()
                if dag_identity is None:
                    raise RuntimeError("Task-DAG lifecycle requires an active execution identity")
                if fanout_topology is None:
                    from contextunity.router.cortex.task_dag import TaskDagLifecycleError

                    raise TaskDagLifecycleError(
                        "Task-DAG fan-out requires compiler-declared topology"
                    )
                routes = [
                    (slot.slot_id, slot.target_node)
                    for slot in fanout_topology.selected_routes(selected)
                ]
            else:
                # Legacy gate-off routing intentionally preserves existing runtime behavior.
                raw_config = state.get("config")
                config_candidate = raw_config if is_object_dict(raw_config) else ir.get("config")
                raw_sources = (
                    config_candidate.get("data_sources")
                    if is_object_dict(config_candidate)
                    else None
                )
                source_types: dict[str, str] = {}
                if is_object_list(raw_sources):
                    from contextunity.router.cortex.compiler.template_loader import (
                        DataSourceDefinition,
                    )

                    for raw_source in raw_sources:
                        if not is_object_dict(raw_source):
                            continue
                        try:
                            source = DataSourceDefinition.model_validate(raw_source)
                        except ValueError:
                            continue
                        source_types[source.binding] = source.type
                routes: list[tuple[str, str]] = []
                if cond_map is not None:
                    for source in selected:
                        target_node = cond_map.get(source_types.get(source, "vector"))
                        if target_node is not None:
                            routes.append((source, target_node))

            expected_slots = tuple(source for source, _target in routes)
            sends: list[Send] = []
            for src, target_node in routes:
                send_state: dict[str, object] = {"__source_binding__": src}
                if dag_identity is not None:
                    from contextunity.router.cortex.task_dag import FanoutContributionRequest

                    send_state["__dag_contribution"] = FanoutContributionRequest(
                        dag_id=dag_identity.graph_id,
                        group_id=f"fanout:{condition_key}",
                        slot_id=src,
                        expected_slots=expected_slots,
                        run_id=dag_identity.run_id,
                        tenant_id=dag_identity.tenant_id,
                    ).as_state_value()
                sends.append(Send(target_node, send_state))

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
                "Condition '%s' resolved to '%s' which is not in condition_map %s. Falling back to '%s'.",
                condition_key,
                resolved,
                list(cond_map.keys()),
                fallback,
            )
            return fallback

        return resolved or "default"

    return _condition_func


__all__ = ["ConditionResult", "create_condition"]

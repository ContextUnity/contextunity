"""Cost-aware model selection for compiled LLM nodes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_object_dict

from ...compiler.state_routing import read_state_input
from ...types import GraphState
from .llm import (
    estimate_prompt_tokens,
    logger,
    optional_positive_float,
    task_type_for_llm_node,
)
from .llm_support import LLMNodeRuntime, ModelSelection

if TYPE_CHECKING:
    from contextunity.core import ContextToken


async def select_runtime_model(
    runtime: LLMNodeRuntime,
    state: GraphState,
    ctx_token: ContextToken,
    tenant_id: str,
) -> ModelSelection:
    """Resolve the effective model without weakening conductor fail-closed behavior."""
    node_spec = runtime.node_spec
    nc = runtime.node_config
    node_name = runtime.node_name
    model_name = runtime.model_name
    state_input_key = runtime.state_input_key
    _estimate_prompt_tokens = estimate_prompt_tokens
    _optional_positive_float = optional_positive_float
    _task_type_for_llm_node = task_type_for_llm_node

    # Cost-aware model selection (M05): when conductor is on, CheapestViable may
    # replace the static node model. Node model is default_safe unless config pins.
    # Fail-closed: empty tenant, catalog missing, or reject → no silent static use.
    selected_model = model_name
    conductor_dynamic: dict[str, object] | None = None
    from contextunity.router.conductor.federated import federated_binding_from_state
    from contextunity.router.conductor.runtime import select_model_runtime
    from contextunity.router.cortex.config_resolution import metadata_project_config
    from contextunity.router.cortex.node_observation import (
        build_node_scope_path,
        is_node_role,
    )

    project_cfg = metadata_project_config(state)
    # Explicit pin only when node/graph author sets pinned_model — not the soft model field.
    pinned: str | None = None
    for candidate in (
        node_spec.get("pinned_model"),
        nc.pinned_model,
    ):
        if isinstance(candidate, str) and candidate.strip():
            pinned = candidate.strip()
            break
    role_raw = node_spec.get("node_role") or nc.node_role or "worker"
    node_role = str(role_raw) if role_raw is not None else "worker"
    if not is_node_role(node_role):
        node_role = "worker"
    task_type = _task_type_for_llm_node(node_spec, nc.task_type)
    metadata_raw = state.get("metadata")
    graph_name_raw = metadata_raw.get("graph_name") if is_object_dict(metadata_raw) else None
    graph_name = graph_name_raw if isinstance(graph_name_raw, str) else ""
    brain_client = None
    if tenant_id:
        try:
            from contextunity.router.cortex.compiler.platform_tools.brain.client import (
                get_brain_client,
            )

            brain_client = get_brain_client(tenant_id, ctx_token)
        except (ImportError, OSError, RuntimeError, ConfigurationError) as exc:
            # Q evidence is optional; selection continues without Brain.
            logger.warning(
                "LLM Node '%s': brain client unavailable for conductor Q: %s",
                node_name,
                str(exc),
            )
            brain_client = None

    # Budget: node/config override, else C0∪C1 conductor max via resolve.
    node_budget = nc.max_cost_usd
    if node_budget is None:
        node_budget = _optional_positive_float(node_spec.get("max_cost_usd"))

    # Token estimate from prompt material already in state.
    prompt_material = read_state_input(state, state_input_key)
    in_tok = max(1, _estimate_prompt_tokens(prompt_material))
    out_tok = max(1, in_tok // 2)

    chosen, selection, conductor_pol = await select_model_runtime(
        tenant_id=tenant_id,
        task_type=task_type,
        node_role=node_role,
        project_config=project_cfg,
        brain_client=brain_client,
        pinned_model=pinned,
        default_safe_model=model_name or None,
        max_cost_usd=node_budget,
        input_tokens_estimate=in_tok,
        output_tokens_estimate=out_tok,
        federated_binding=federated_binding_from_state(state),
        scope_path=build_node_scope_path(tenant_id, graph_name, node_name) if tenant_id else None,
    )

    if selection is not None and selection.reason != "cost_aware_disabled":
        from . import llm as llm_facade

        dispatch_custom_event = llm_facade.dispatch_custom_event
        try:
            dispatch_custom_event(
                str(selection.to_metadata().get("event_type") or "router.model.selected"),
                selection.to_metadata(),
            )
        except RuntimeError:
            from contextunity.router.conductor import record_conductor_runtime_alarm

            record_conductor_runtime_alarm("model_selection_event_dispatch_failed")
            logger.warning(
                "LLM Node '%s': conductor event dispatch failed",
                node_name,
                exc_info=True,
            )

    if conductor_pol.cost_aware_enabled:
        if selection is not None and selection.status == "selected" and chosen:
            selected_model = chosen
            conductor_dynamic = {
                "selected_model": selected_model,
                "reason": selection.reason,
            }
        else:
            reason = selection.reason if selection is not None else "catalog_missing"
            from contextunity.router.core.exceptions import RouterLLMError

            raise RouterLLMError(
                message=(
                    f"Node '{node_name}': cost-aware model selection rejected "
                    f"({reason}); refusing static fallback"
                ),
                node_name=node_name,
                model=model_name,
            )
    elif chosen:
        selected_model = chosen

    return ModelSelection(
        selected_model=selected_model,
        conductor_dynamic=conductor_dynamic,
    )


__all__ = ["select_runtime_model"]

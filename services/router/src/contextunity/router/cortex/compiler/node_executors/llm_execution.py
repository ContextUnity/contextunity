"""Ordered runtime orchestration for one compiled LLM node call."""

from __future__ import annotations

from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.exceptions import RouterLLMError

from ...types import GraphState, StateUpdate
from .llm import logger
from .llm_request import prepare_model_request
from .llm_result import invoke_model_and_build_result
from .llm_selection import select_runtime_model
from .llm_support import LLMNodeRuntime


async def execute_llm(
    runtime: LLMNodeRuntime,
    state: GraphState,
    config: RunnableConfig,
) -> StateUpdate:
    """Execute the original token → selection → request → result sequence."""
    node_name = runtime.node_name
    model_name = runtime.model_name

    logger.debug("Executing LLM Node: %s (model: %s)", node_name, model_name)

    # Resolve tenant_id from ContextToken (SPOT: Token is Single Point of Truth).
    # SecureNode has already attenuated the token with exact Shield scopes,
    # so create_llm can auto-infer shield_key_name from token.permissions.
    ctx_token = state.get("__token__")
    if ctx_token is None:
        raise RouterLLMError(
            message="Context token missing in state",
            node_name=node_name,
            model=model_name,
        )
    from contextunity.router.cortex.tenant_resolution import resolve_token_tenant

    tenant_id = resolve_token_tenant(ctx_token, boundary=f"LLM node {node_name!r}")

    logger.debug(
        "LLM Node '%s': tenant_id=%s",
        node_name,
        tenant_id,
    )

    selection = await select_runtime_model(runtime, state, ctx_token, tenant_id)
    prepared = prepare_model_request(runtime, state, selection.selected_model, tenant_id)
    return await invoke_model_and_build_result(
        runtime,
        prepared,
        selection.conductor_dynamic,
        state,
        config,
    )


__all__ = ["execute_llm"]

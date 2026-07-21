"""Cancellation parity for the capability-stripped node wrapper."""

from __future__ import annotations

import asyncio

import pytest
from contextunity.core import ContextToken
from contextunity.core.tokens import TokenBuilder
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.context import (
    get_current_access_token,
    reset_current_access_token,
    set_current_access_token,
)
from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.node_observation import NodeExecutionObservation
from contextunity.router.cortex.secure_node import (
    build_node_execution_observation,
    make_secure_node,
)
from contextunity.router.cortex.types import GraphState, StateUpdate


@pytest.mark.asyncio
async def test_secure_node_restores_parent_token_after_cancellation(monkeypatch) -> None:
    """A BaseException cancellation still runs finalization and restores context."""
    config = RouterConfig()
    config.memory.synapse_post_node_recording_enabled = True
    set_core_config(config)
    root_token = TokenBuilder().mint_root(
        user_ctx={"user_id": "cancel-user"},
        permissions=["router:execute"],
        ttl_s=3600,
        allowed_tenants=["default"],
    )

    def _resolve_tenants(
        state: GraphState,
        node_name: str,
        *,
        token: ContextToken | None = None,
        node_spec: CompilerNodeSpec | None = None,
    ) -> tuple[str, ...]:
        _ = state, node_name, token, node_spec
        return ("default",)

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.resolve_node_effective_tenants",
        _resolve_tenants,
    )

    cancellation = asyncio.CancelledError()

    async def _cancelled_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        raise cancellation

    observed_errors: list[BaseException | None] = []

    def _capture_observation(
        *,
        node_name: str,
        node_spec: CompilerNodeSpec,
        state: GraphState,
        token: ContextToken,
        started_at: float,
        result: StateUpdate | None,
        error: BaseException | None,
    ) -> NodeExecutionObservation:
        observed_errors.append(error)
        return build_node_execution_observation(
            node_name=node_name,
            node_spec=node_spec,
            state=state,
            token=token,
            started_at=started_at,
            result=result,
            error=error,
        )

    async def _record_observation(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        _ = observation, access_token

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.build_node_execution_observation",
        _capture_observation,
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _record_observation,
    )

    secure = make_secure_node(
        "cancelled",
        _cancelled_node,
        {"pii_masking": False},
        requires_llm=False,
    )
    token_ref = set_current_access_token(root_token)
    try:
        with pytest.raises(asyncio.CancelledError) as raised:
            await secure({"state": "init"}, {})
        assert raised.value is cancellation
        assert observed_errors == [cancellation]
        restored = get_current_access_token()
        assert restored is not None
        assert restored.token_id == root_token.token_id
    finally:
        reset_current_access_token(token_ref)
        reset_core_config()

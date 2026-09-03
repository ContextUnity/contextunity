"""Public cancellation cleanup contract for secure nodes."""

import asyncio

import pytest
from contextunity.core.tokens import TokenBuilder
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.context import (
    get_current_access_token,
    reset_current_access_token,
    set_current_access_token,
)
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import GraphState, StateUpdate, require_graph_state


@pytest.mark.asyncio
async def test_secure_node_restores_parent_token_after_cancellation() -> None:
    """Public wrapper cancellation restores the caller's active token."""
    root_token = TokenBuilder().mint_root(
        user_ctx={"user_id": "cancel-user"},
        permissions=["router:execute"],
        ttl_s=3600,
        allowed_tenants=["default"],
    )
    cancellation = asyncio.CancelledError()

    async def cancelled_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        raise cancellation

    secure = make_secure_node(
        "cancelled",
        cancelled_node,
        {"pii_masking": False, "allowed_tenants": ["default"]},
        requires_llm=False,
    )
    token_ref = set_current_access_token(root_token)
    try:
        with pytest.raises(asyncio.CancelledError) as raised:
            await secure(
                require_graph_state(
                    {
                        "tenant_id": "default",
                        "metadata": {
                            "graph_name": "project:project-1:default",
                            "project_config": {
                                "project_id": "project-1",
                                "registration_hash": "a" * 64,
                                "allowed_tenants": ["default"],
                                "graph": {
                                    "default": {
                                        "config": {},
                                        "nodes": [{"name": "cancelled", "type": "agent"}],
                                    }
                                },
                            },
                        },
                    }
                ),
                {},
            )

        assert raised.value is cancellation
        restored = get_current_access_token()
        assert restored is not None
        assert restored.token_id == root_token.token_id
    finally:
        reset_current_access_token(token_ref)


pytestmark = pytest.mark.ordinary

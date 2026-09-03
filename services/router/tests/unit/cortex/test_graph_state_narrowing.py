"""Fail-closed narrowing at the secure LangGraph node boundary."""

from __future__ import annotations

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from langchain_core.runnables import RunnableConfig
from typing_extensions import Protocol, runtime_checkable

from contextunity.router.core.context import (
    get_accumulated_provenance,
    get_current_access_token,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import GraphState, StateUpdate, require_graph_state


@runtime_checkable
class _ForeignNodeIngress(Protocol):
    async def __call__(self, state: object, config: RunnableConfig) -> StateUpdate: ...


def test_require_graph_state_preserves_partial_state_identity() -> None:
    """The open runtime representation does not require every TypedDict field."""
    state: dict[str, object] = {"domain_value": object()}

    narrowed = require_graph_state(state)

    assert narrowed is state


@pytest.mark.parametrize("value", [None, "not a state", ["not", "a", "state"]])
def test_require_graph_state_rejects_non_mapping_values(value: object) -> None:
    """A hard graph-state boundary must not substitute an empty state."""
    with pytest.raises(TypeError):
        require_graph_state(value)


def test_require_graph_state_rejects_non_string_keys() -> None:
    """Keys are part of the mutable graph-state representation contract."""
    invalid_state: dict[object, object] = {1: "invalid"}

    with pytest.raises(TypeError):
        require_graph_state(invalid_state)


@pytest.mark.asyncio
async def test_secure_node_invalid_ingress_fails_closed_without_execution_or_telemetry() -> None:
    """Invalid public ingress preserves token and telemetry state without execution."""
    node_calls = 0
    root_token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=["router:execute"],
        ttl_s=3600,
        allowed_tenants=["default"],
    )

    async def node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        nonlocal node_calls
        _ = state, config
        node_calls += 1
        return {}

    accumulator_ref = init_provenance_accumulator()
    token_ref = set_current_access_token(root_token)
    secure = make_secure_node("invalid-ingress", node, {"pii_masking": False}, requires_llm=False)
    assert isinstance(secure, _ForeignNodeIngress)
    try:
        with pytest.raises(TypeError):
            await secure("not a state", {})

        assert get_current_access_token() is root_token
        assert get_accumulated_provenance() == []
        assert node_calls == 0
    finally:
        reset_current_access_token(token_ref)
        reset_provenance_accumulator(accumulator_ref)


@pytest.mark.asyncio
async def test_secure_node_uses_a_copy_with_an_attenuated_token() -> None:
    """Accepted caller state remains unchanged while the node receives its copied token state."""
    root_token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=["router:execute"],
        ttl_s=3600,
        allowed_tenants=["default"],
    )
    input_state: dict[str, object] = {
        "tenant_id": "default",
        "metadata": {"project_config": {"allowed_tenants": ["default"], "graph": {}}},
        "access_token": root_token,
    }
    received_state: GraphState | None = None

    async def node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        nonlocal received_state
        _ = config
        received_state = state
        return {}

    secure = make_secure_node(
        "copied-state",
        node,
        {"pii_masking": False},
        requires_llm=False,
    )
    token_ref = set_current_access_token(root_token)
    try:
        await secure(require_graph_state(input_state), {})
    finally:
        reset_current_access_token(token_ref)

    assert "__token__" not in input_state
    assert received_state is not None
    assert received_state is not input_state
    assert received_state["access_token"] is root_token
    assert isinstance(received_state["__token__"], ContextToken)


pytestmark = pytest.mark.ordinary

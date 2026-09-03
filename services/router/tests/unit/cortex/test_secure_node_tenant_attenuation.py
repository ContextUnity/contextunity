"""Public tenant-attenuation audit-trail tests for secure nodes."""

import pytest
from contextunity.core.tokens import ContextToken
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.context import get_accumulated_provenance, get_current_access_token
from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import (
    GraphState,
    NodeAction,
    NodeFunc,
    RegisteredProjectConfig,
    require_graph_state,
)

from .secure_node_test_support import (
    _attenuation_entries,
    _set_multi_tenant_token,
    _set_token,
    _sync_node,
    multi_tenant_root_token,
    root_token,
)

__all__ = ["_set_multi_tenant_token", "_set_token", "multi_tenant_root_token", "root_token"]


def _state(*, allowed_tenants: list[str]) -> GraphState:
    project_config: RegisteredProjectConfig = {
        "project_id": "tenant-a",
        "allowed_tenants": ["default", "tenant-a", "tenant-b", "tenant-c"],
        "policy": {},
        "conductor": {},
        "observability": {},
        "services": {},
        "tools": [],
        "graph": {},
        "nodes": [],
        "registration_hash": "a" * 64,
    }
    return require_graph_state(
        {
            "tenant_id": "tenant-a",
            "metadata": {"project_config": project_config},
            "access_token": ContextToken(
                token_id="state-token",
                user_id="test-user",
                allowed_tenants=tuple(allowed_tenants),
                permissions=(),
            ),
        }
    )


def _secure(
    node_name: str,
    allowed_tenants: list[str],
    *,
    node_action: NodeAction = _sync_node,
    pass_through: bool = False,
) -> NodeFunc:
    node_spec: CompilerNodeSpec = {"pii_masking": False, "allowed_tenants": allowed_tenants}
    return make_secure_node(
        node_name,
        node_action,
        node_spec,
        requires_llm=False,
        pass_through_token=pass_through,
    )


@pytest.mark.asyncio
async def test_no_narrowing_records_no_attenuation_event(_set_token: ContextToken) -> None:
    """Real project, node, and token scopes emit no event when they match."""
    secure = _secure("same_scope_node", ["default"])

    await secure(_state(allowed_tenants=["default"]), {})

    assert _attenuation_entries(get_accumulated_provenance()) == []


@pytest.mark.asyncio
async def test_graph_level_narrowing_records_attenuation_event(
    _set_multi_tenant_token: ContextToken,
) -> None:
    """The public wrapper records a real node-level tenant intersection."""
    secure = _secure("graph_node", ["tenant-a", "tenant-b"])

    await secure(_state(allowed_tenants=["tenant-a", "tenant-b", "tenant-c"]), {})

    entries = _attenuation_entries(get_accumulated_provenance())
    assert len(entries) == 1
    assert entries[0].startswith("attenuation:graph_node:")
    assert "parent=tenant-a,tenant-b,tenant-c" in entries[0]
    assert "child=tenant-a,tenant-b" in entries[0]


@pytest.mark.asyncio
async def test_sequential_graph_and_node_narrowing_is_monotonic_exact_child_scopes(
    _set_multi_tenant_token: ContextToken,
) -> None:
    """Each public call executes with exactly its own narrowed tenant scope."""
    observed_scopes: list[tuple[str, ...]] = []

    def observe_scope(state: GraphState, config: RunnableConfig) -> dict[str, object]:
        _ = state, config
        token = get_current_access_token()
        assert token is not None
        observed_scopes.append(token.allowed_tenants)
        return {"result": "scope-observed"}

    observed_action: NodeAction = observe_scope
    graph_secure = _secure(
        "graph_node",
        ["tenant-a", "tenant-b"],
        node_action=observed_action,
    )
    leaf_secure = _secure("leaf_node", ["tenant-a"], node_action=observed_action)
    state = _state(allowed_tenants=["tenant-a", "tenant-b", "tenant-c"])

    await graph_secure(state, {})
    await leaf_secure(state, {})

    assert observed_scopes == [("tenant-a", "tenant-b"), ("tenant-a",)]
    assert [frozenset(scope) for scope in observed_scopes] == [
        frozenset({"tenant-a", "tenant-b"}),
        frozenset({"tenant-a"}),
    ]
    entries = _attenuation_entries(get_accumulated_provenance())
    assert len(entries) == 2


@pytest.mark.asyncio
async def test_pass_through_records_no_attenuation_event(
    _set_multi_tenant_token: ContextToken,
) -> None:
    """Pass-through bypasses real tenant attenuation and its audit event."""
    secure = _secure("infra_node", ["tenant-a"], pass_through=True)

    await secure(_state(allowed_tenants=["tenant-a", "tenant-b", "tenant-c"]), {})

    assert _attenuation_entries(get_accumulated_provenance()) == []


pytestmark = pytest.mark.ordinary

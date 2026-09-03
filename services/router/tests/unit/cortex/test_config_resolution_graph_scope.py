"""Active-graph config resolution and secure-node composition."""

from __future__ import annotations

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.context import (
    get_current_access_token,
    reset_current_access_token,
    set_current_access_token,
)
from contextunity.router.cortex.config_resolution import (
    get_graph_runtime_config,
    get_node_config,
    get_node_manifest_config,
)
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import (
    GraphState,
    RegisteredProjectConfig,
    StateUpdate,
    require_graph_state,
)


def _two_graph_project() -> RegisteredProjectConfig:
    """Registered projection with an alpha denormalized entry and nested beta entry."""
    return {
        "project_id": "demo",
        "allowed_tenants": ["tenant-a", "tenant-b", "tenant-c"],
        "graph": {
            "alpha": {
                "allowed_tenants": ["tenant-a", "tenant-b"],
                "config": {
                    "planner_prompt": "PROMPT_A",
                    "model_key": "openai/gpt-a",
                    "node_tool_bindings": {"planner": {"tool_alpha": "execute"}},
                },
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "prompt_signature": "sig-alpha-nested",
                        "allowed_tenants": ["tenant-a"],
                    },
                ],
            },
            "beta": {
                "allowed_tenants": ["tenant-b", "tenant-c"],
                "config": {
                    "planner_prompt": "PROMPT_B",
                    "model_key": "openai/gpt-b",
                    "node_tool_bindings": {"nested_planner": {"tool_beta": "execute"}},
                },
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "prompt_signature": "sig-beta-nested",
                        "allowed_tenants": ["tenant-b"],
                    },
                    {
                        "name": "nested_planner",
                        "type": "llm",
                        "prompt_signature": "sig-beta-nested-only",
                        "allowed_tenants": ["tenant-b"],
                    },
                ],
            },
        },
        "nodes": [
            {
                "name": "planner",
                "type": "llm",
                "graph_key": "alpha",
                "prompt_signature": "sig-alpha-denormalized",
                "allowed_tenants": ["tenant-a"],
            },
            {
                "name": "planner",
                "type": "llm",
                "graph_key": "beta",
                "prompt_signature": "sig-beta-denormalized",
                "allowed_tenants": ["tenant-b"],
            },
        ],
        "registration_hash": "a" * 64,
    }


def test_get_graph_runtime_config_isolates_alpha_beta_and_tool_bindings() -> None:
    project = _two_graph_project()

    alpha = get_graph_runtime_config(project, graph_key="alpha")
    beta = get_graph_runtime_config(project, graph_key="beta")

    assert alpha == {
        "model_key": "openai/gpt-a",
        "node_prompts": {"planner": "PROMPT_A"},
        "node_tool_bindings": {"planner": {"tool_alpha": "execute"}},
    }
    assert beta == {
        "model_key": "openai/gpt-b",
        "node_prompts": {"planner": "PROMPT_B"},
        "node_tool_bindings": {"nested_planner": {"tool_beta": "execute"}},
    }


def test_graph_runtime_config_denies_unscoped_unknown_missing_and_invalid_entries() -> None:
    """Runtime bags never select another graph when lookup cannot resolve one entry."""
    project = _two_graph_project()
    graph = project.get("graph")
    assert graph is not None
    graph["missing-config"] = {"nodes": []}
    graph["invalid-config"] = {"config": {"model_key": 3}}

    assert get_graph_runtime_config(project) == {}
    assert get_graph_runtime_config(project, graph_key="unknown") == {}
    assert get_graph_runtime_config(project, graph_key="missing-config") == {}
    assert get_graph_runtime_config(project, graph_key="invalid-config") == {}
    assert get_node_config(project, "planner", graph_key="unknown") == {}


def test_get_node_config_prefers_denormalized_entry_then_nested_active_graph_entry() -> None:
    """The registered L4 projection wins; otherwise graph-local manifest ingress is coerced."""
    project = _two_graph_project()

    alpha = get_node_config(project, "planner", graph_key="alpha")
    beta = get_node_config(project, "planner", graph_key="beta")

    assert alpha.get("prompt_signature") == "sig-alpha-denormalized"
    assert beta.get("prompt_signature") == "sig-beta-denormalized"
    assert beta.get("graph_key") == "beta"


def test_get_node_config_without_key_fails_closed_on_ambiguous_name() -> None:
    """Same-named multi-graph nodes must not return a denormalized first match."""
    assert get_node_config(_two_graph_project(), "planner") == {}


@pytest.mark.asyncio
async def test_metadata_graph_name_composes_manifest_lookup_and_tenant_attenuation() -> None:
    """Metadata graph name selects beta config before the public secure-node boundary."""
    project = _two_graph_project()
    root_token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=[
            "router:execute",
            "privacy:anonymize",
            "privacy:deanonymize",
            "privacy:check_pii",
            "tool:tool_beta",
            "tool:tool_beta:execute",
        ],
        ttl_s=3600,
        allowed_tenants=["tenant-a", "tenant-b", "tenant-c"],
    )
    state = require_graph_state(
        {
            "tenant_id": "tenant-b",
            "metadata": {
                "graph_name": "tenant-b:beta",
                "project_config": project,
            },
            "access_token": root_token,
        }
    )
    observed_tokens: list[ContextToken] = []

    async def observe_token(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        token = get_current_access_token()
        assert token is not None
        observed_tokens.append(token)
        return {}

    node_config = get_node_manifest_config(state, "nested_planner")
    secure = make_secure_node("nested_planner", observe_token, node_config, requires_llm=False)

    token_ref = set_current_access_token(root_token)
    try:
        await secure(state, {})
    finally:
        reset_current_access_token(token_ref)

    assert node_config.get("graph_key") == "beta"
    assert len(observed_tokens) == 1
    assert observed_tokens[0].allowed_tenants == ("tenant-b",)
    assert observed_tokens[0].has_permission("tool:tool_beta:execute")
    assert not observed_tokens[0].has_permission("tool:tool_alpha:execute")


pytestmark = pytest.mark.ordinary

"""Active-graph scoping for runtime config and node lookup (alpha8 multi-graph)."""

from __future__ import annotations

from contextunity.router.cortex.config_resolution import (
    get_graph_runtime_config,
    get_node_config,
)


def _two_graph_project() -> dict[str, object]:
    return {
        "project_id": "demo",
        "graph": {
            "alpha": {
                "config": {
                    "planner_prompt": "PROMPT_A",
                    "model_key": "openai/gpt-a",
                    "node_tool_bindings": {"planner": {"tool_a": "execute"}},
                },
                "nodes": [
                    {"name": "planner", "type": "llm", "prompt_signature": "sig-a"},
                ],
            },
            "beta": {
                "config": {
                    "planner_prompt": "PROMPT_B",
                    "model_key": "openai/gpt-b",
                    "node_tool_bindings": {"planner": {"tool_b": "execute"}},
                },
                "nodes": [
                    {"name": "planner", "type": "llm", "prompt_signature": "sig-b"},
                ],
            },
        },
        "nodes": [
            {"name": "planner", "type": "llm", "prompt_signature": "sig-a"},
            {"name": "planner", "type": "llm", "prompt_signature": "sig-b"},
        ],
    }


def test_get_graph_runtime_config_scoped_to_graph_key() -> None:
    project = _two_graph_project()
    alpha = get_graph_runtime_config(project, graph_key="alpha")
    beta = get_graph_runtime_config(project, graph_key="beta")
    assert alpha.get("node_prompts") == {"planner": "PROMPT_A"}
    assert beta.get("node_prompts") == {"planner": "PROMPT_B"}
    assert alpha.get("model_key") == "openai/gpt-a"
    assert beta.get("model_key") == "openai/gpt-b"


def test_get_graph_runtime_config_multi_graph_without_key_is_empty() -> None:
    """Fail closed: never cross-merge multi-graph prompt bags."""
    project = _two_graph_project()
    assert get_graph_runtime_config(project) == {}


def test_get_node_config_prefers_active_graph() -> None:
    project = _two_graph_project()
    a = get_node_config(project, "planner", graph_key="alpha")
    b = get_node_config(project, "planner", graph_key="beta")
    assert a.get("prompt_signature") == "sig-a"
    assert b.get("prompt_signature") == "sig-b"


def test_get_node_config_without_key_fails_closed_on_ambiguous_name() -> None:
    """Multi-graph same node name must not return first denormalized match."""
    project = _two_graph_project()
    assert get_node_config(project, "planner") == {}


def test_get_node_config_stamps_graph_key_from_entry() -> None:
    """Lookup via graph[key].nodes stamps graph_key when wire node omitted it."""
    project = {
        "project_id": "demo",
        "graph": {
            "alpha": {
                "config": {"planner_prompt": "P"},
                "nodes": [{"name": "planner", "type": "llm", "prompt_signature": "sig"}],
            }
        },
        "nodes": [],
    }
    node = get_node_config(project, "planner", graph_key="alpha")
    assert node.get("prompt_signature") == "sig"
    assert node.get("graph_key") == "alpha"

"""Tests for CLI introspection wire parsing."""

from __future__ import annotations

from contextunity.cli.introspection_client import (
    extract_introspection_projects,
    parse_introspection_project,
)


def test_parse_introspection_project_round_trip() -> None:
    wire: dict[str, object] = {
        "project_id": "demo",
        "tools": [{"name": "search", "type": "platform"}],
        "graphs": {
            "main": {
                "name": "main",
                "default": True,
                "source": "inline",
                "nodes": [{"name": "n1", "type": "llm", "model": "gpt-test"}],
                "edges": [{"from": "n1", "to": "n2"}],
            }
        },
        "services": {"brain": {"enabled": True}},
        "policy": {
            "default_llm": "gpt-test",
            "fallback_llms": ["gpt-backup"],
        },
    }
    parsed = parse_introspection_project(wire)
    assert parsed.get("project_id") == "demo"
    tools = parsed.get("tools")
    graphs = parsed.get("graphs")
    policy = parsed.get("policy")
    services = parsed.get("services")
    assert tools is not None
    assert graphs is not None
    assert policy is not None
    assert services is not None
    assert tools[0].get("name") == "search"
    main = graphs.get("main")
    assert main is not None
    nodes = main.get("nodes")
    edges = main.get("edges")
    assert nodes is not None
    assert edges is not None
    assert nodes[0].get("model") == "gpt-test"
    assert edges[0].get("from_") == "n1"
    assert policy.get("default_llm") == "gpt-test"
    brain = services.get("brain")
    assert brain is not None
    assert brain.get("enabled") is True


def test_extract_introspection_projects_skips_invalid_rows() -> None:
    payload: dict[str, object] = {
        "projects": [
            {"project_id": "ok", "tools": []},
            {"no_id": True},
            "not-a-dict",
        ]
    }
    out = extract_introspection_projects(payload)
    assert len(out) == 1
    assert out[0].get("project_id") == "ok"

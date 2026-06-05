"""Tests for CLI introspection wire parsing."""

from __future__ import annotations

from contextunity.cli.introspection_client import (
    extract_introspection_projects,
    parse_introspection_project,
)


def test_parse_introspection_project_round_trip() -> None:
    wire = {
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
            "langfuse_tracing": False,
        },
    }
    parsed = parse_introspection_project(wire)
    assert parsed["project_id"] == "demo"
    assert parsed["tools"][0]["name"] == "search"
    assert parsed["graphs"]["main"]["nodes"][0]["model"] == "gpt-test"
    assert parsed["graphs"]["main"]["edges"][0]["from_"] == "n1"
    assert parsed["policy"]["default_llm"] == "gpt-test"
    assert parsed["services"]["brain"]["enabled"] is True


def test_extract_introspection_projects_skips_invalid_rows() -> None:
    payload = {
        "projects": [
            {"project_id": "ok", "tools": []},
            {"no_id": True},
            "not-a-dict",
        ]
    }
    out = extract_introspection_projects(payload)
    assert len(out) == 1
    assert out[0]["project_id"] == "ok"

"""Unit tests for agent hierarchy builder."""

from __future__ import annotations

from contextunity.forge.dashboard.pages.hierarchy import build_agent_hierarchy


def test_build_agent_hierarchy_from_provenance() -> None:
    events = [
        {
            "agent_id": "router:parent",
            "tenant_id": "sample_project",
            "metadata": {"provenance": ["router:parent", "router:subagent:child"]},
        },
        {
            "agent_id": "router:subagent:child",
            "metadata": {},
        },
    ]
    result = build_agent_hierarchy(events)
    assert result["tree"]
    assert len(result["nodes"]) >= 2
    assert result["edges"]

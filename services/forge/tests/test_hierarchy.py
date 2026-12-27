"""Unit tests for agent hierarchy builder."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.pages.agent_pages import agent_hierarchy_context
from contextunity.forge.dashboard.pages.hierarchy import build_agent_hierarchy


def test_build_agent_hierarchy_uses_top_level_provenance_not_legacy_metadata() -> None:
    events: list[JsonDict] = [
        {
            "agent_id": "router:parent",
            "tenant_id": "sample_project",
            "provenance": ["router:parent", "router:subagent:child"],
            "metadata": {"provenance": ["legacy:ignored"]},
        },
        {
            "agent_id": "worker:singleton",
            "metadata": {},
        },
    ]
    assert build_agent_hierarchy(events) == {
        "roots": ["router:parent", "worker:singleton"],
        "nodes": [
            {
                "id": "router:parent",
                "label": "Router Parent",
                "type": "router",
            },
            {
                "id": "router:subagent:child",
                "label": "Router Subagent Child",
                "type": "router",
            },
            {
                "id": "worker:singleton",
                "label": "Worker Singleton",
                "type": "worker",
            },
        ],
        "edges": [{"from": "router:parent", "to": "router:subagent:child"}],
    }


def test_build_agent_hierarchy_deduplicates_cycles_and_shared_descendants() -> None:
    graph = build_agent_hierarchy(
        [
            {"provenance": ["router:a", "router:shared"]},
            {"provenance": ["worker:b", "router:shared"]},
            {"provenance": ["router:a", "worker:b", "router:a"]},
        ]
    )

    assert graph["roots"] == []
    assert graph["nodes"] == [
        {"id": "router:a", "label": "Router A", "type": "router"},
        {"id": "router:shared", "label": "Router Shared", "type": "router"},
        {"id": "worker:b", "label": "Worker B", "type": "worker"},
    ]
    assert graph["edges"] == [
        {"from": "router:a", "to": "router:shared"},
        {"from": "worker:b", "to": "router:shared"},
        {"from": "router:a", "to": "worker:b"},
        {"from": "worker:b", "to": "router:a"},
    ]


@pytest.mark.asyncio
async def test_agent_hierarchy_context_reads_exact_trace_with_tenant_scope() -> None:
    class DetailClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str | None]] = []
            self.closed = False

        async def admin_get_trace_details(
            self, trace_id: str, *, tenant_id: str | None = None
        ) -> JsonDict:
            self.calls.append((trace_id, tenant_id))
            return {"agent_id": "router:parent", "provenance": ["router:parent"]}

        async def close(self) -> None:
            self.closed = True

    client = DetailClient()

    context = await agent_hierarchy_context("trace-1", tenant_id="acme", client=client)

    assert client.calls == [("trace-1", "acme")]
    assert client.closed is False
    assert context["total_events"] == 1
    assert context["hierarchy"]["nodes"] == [
        {"id": "router:parent", "label": "Router Parent", "type": "router"}
    ]


def test_hierarchy_template_embeds_a_safe_directed_graph() -> None:
    from contextunity.forge.dashboard.jinja_env import dashboard_templates

    class Request:
        state = SimpleNamespace(csp_nonce="test-nonce")

        def url_for(self, name: str) -> str:
            assert name == "agent_hierarchy"
            return "/agents/hierarchy/"

    hierarchy = build_agent_hierarchy(
        [{"provenance": ["router:parent", "router:child</script><script>evil()"]}]
    )
    template = dashboard_templates().env.get_template(
        "dashboard/grid_templates/agent_hierarchy_body.html"
    )

    html = template.render(
        request=Request(), trace_id="trace-1", total_events=1, hierarchy=hierarchy
    )

    assert 'id="hierarchy-data"' in html
    assert '<script nonce="test-nonce">' in html
    assert 'type: "graph"' in html
    assert 'type: "tree"' not in html
    assert "child</script><script>evil()" not in html
    assert "\\u003c/script\\u003e" in html

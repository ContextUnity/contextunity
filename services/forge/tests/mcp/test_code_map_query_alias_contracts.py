"""Public local-MCP forwarding contracts for Code Map query aliases."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonObject
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

pytest_plugins = ("support.workspace_mcp_fixtures",)


def code_map_result(structured_content: object) -> JsonObject:
    """Extract the public Code Map result from a FastMCP response envelope."""
    response = as_json_dict(as_json_dict(structured_content)["result"])
    return as_json_dict(response["result"])


@pytest.mark.asyncio
async def test_public_local_mcp_aliases_forward_to_observable_code_map_results(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def before() -> None:\n"
        "    pass\n\n"
        "def target() -> None:\n"
        "    pass\n\n"
        "def caller() -> None:\n"
        "    target()\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)

    async with Client(server.create_local_mcp()) as client:
        explained = await client.call_tool(
            "code_map_explain",
            {"selector": "function:target", "profile": "tests", "refresh": "never"},
        )
        inspected = await client.call_tool(
            "code_map_inspect",
            {"selector": "function:target", "context_lines": 1, "refresh": "never"},
        )
        impacted = await client.call_tool(
            "code_map_impact",
            {
                "selector": "function:target",
                "view": "paths-only",
                "profile": "security",
                "refresh": "never",
            },
        )
        overview = await client.call_tool(
            "code_map_overview",
            {
                "component": "packages/core",
                "source_class": "production",
                "profile": "contract",
                "refresh": "never",
            },
        )
        analyzed = await client.call_tool(
            "code_map_analyze",
            {"analysis_sql": "SELECT name FROM nodes WHERE name = 'target'", "refresh": "never"},
        )

    explained_result = code_map_result(explained.structured_content or {})
    inspected_result = code_map_result(inspected.structured_content or {})
    impacted_result = code_map_result(impacted.structured_content or {})
    overview_result = code_map_result(overview.structured_content or {})
    analyzed_result = code_map_result(analyzed.structured_content or {})

    assert as_json_dict(as_json_dict(explained_result["impact"])["analysis"])["profile"] == "tests"
    inspected_source = as_json_dict(inspected_result["source"])
    source_content = inspected_source["content"]
    assert isinstance(source_content, str)
    assert "def caller() -> None:" not in source_content
    assert as_json_dict(impacted_result["analysis"])["profile"] == "security"
    assert impacted_result["mode"] == "paths-only"
    assert as_json_dict(overview_result["scope"])["profile"] == "contract"
    assert analyzed_result["columns"] == ["name"]
    assert analyzed_result["rows"] == [["target"]]

"""Public FastMCP Code Map impact contracts."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from support.workspace_mcp_fixtures import build_code_map_for_test

from contextunity.forge.workspace.contracts import CodeMapStaleResult

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_code_map_impact_profile_is_wired_and_bounded(
    workspace: Path,
) -> None:
    from fastmcp import Client

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        (
            "def target() -> None:\n    pass\n\n"
            "def caller() -> None:\n    target()\n\n"
            "def second_caller() -> None:\n    target()\n"
        ),
        encoding="utf-8",
    )
    build_code_map_for_test(tools)

    async with Client(server.create_local_mcp()) as client:
        result = await client.call_tool(
            "code_map_impact",
            {
                "selector": "function:target",
                "depth": 1,
                "view": "summary",
                "profile": "release",
                "limit": 1,
                "refresh": "never",
            },
        )

    assert result.structured_content is not None
    payload = result.structured_content["result"]
    assert isinstance(payload, dict)
    response = CodeMapStaleResult.model_validate(payload)
    analysis = as_json_dict(response.result["analysis"])

    assert response.operation == "impact"
    assert response.evidence_currentness == "unchecked_source"
    assert analysis["profile"] == "release"
    assert analysis["risk_level"] == "high"
    assert all(len(value) <= 1 for value in analysis.values() if isinstance(value, list))
    assert len(as_json_dict_list(response.result["levels"])) == 2
    assert response.result["truncated"] is True
    assert response.result["response_truncated"] is False


@pytest.mark.asyncio
async def test_code_map_impact_reports_boundary_evidence_truncation(
    workspace: Path,
) -> None:
    from fastmcp import Client

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        (
            "import os\n\n"
            "def target() -> tuple[str | None, str | None]:\n"
            "    return os.getenv('FIRST_BOUNDARY'), os.getenv('SECOND_BOUNDARY')\n"
        ),
        encoding="utf-8",
    )
    build_code_map_for_test(tools)

    async with Client(server.create_local_mcp()) as client:
        result = await client.call_tool(
            "code_map_impact",
            {
                "selector": "function:target",
                "depth": 1,
                "view": "summary",
                "profile": "release",
                "limit": 1,
                "refresh": "never",
            },
        )

    assert result.structured_content is not None
    payload = result.structured_content["result"]
    assert isinstance(payload, dict)
    response = CodeMapStaleResult.model_validate(payload)

    assert response.operation == "impact"
    assert response.evidence_currentness == "unchecked_source"
    assert response.result["truncated"] is True
    analysis = as_json_dict(response.result["analysis"])
    assert as_json_dict_list(analysis["evidence"])[0]["kind"] == "reads_config"

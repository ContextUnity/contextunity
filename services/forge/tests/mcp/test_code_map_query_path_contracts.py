"""Public generic FastMCP ranked-path behavior."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_public_generic_path_reports_found_not_found_and_profile(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)

    async with Client(server.create_local_mcp()) as client:
        found = await client.call_tool(
            "code_map_query",
            {
                "operation": "path",
                "selector": "function:caller",
                "selector_to": "function:target",
                "profile": "contract",
                "refresh": "never",
            },
        )
        missing = await client.call_tool(
            "code_map_query",
            {
                "operation": "path",
                "selector": "function:missing",
                "selector_to": "function:target",
                "profile": "security",
                "refresh": "never",
            },
        )

    found_envelope = as_json_dict(found.structured_content or {})
    missing_envelope = as_json_dict(missing.structured_content or {})
    found_result = as_json_dict(found_envelope["result"])["result"]
    missing_result = as_json_dict(missing_envelope["result"])["result"]
    assert as_json_dict(found_result)["found"] is True
    assert as_json_dict(as_json_dict(found_result)["ranking"])["profile"] == "contract"
    assert as_json_dict(missing_result)["found"] is False

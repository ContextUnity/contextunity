"""Public explain-profile and generic-query rejection behavior."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict
from support.workspace_mcp_fixtures import build_code_map_for_test

from contextunity.forge.workspace.code_map.index_types import JsonObject

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_code_map_explain_alias_returns_the_requested_public_profile(
    workspace: Path,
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
    build_code_map_for_test(tools)

    async with Client(server.create_local_mcp()) as client:
        called = await client.call_tool(
            "code_map_explain",
            {"selector": "function:target", "profile": "contract", "refresh": "never"},
        )

    assert called.structured_content is not None
    structured_content: object = called.structured_content
    envelope = as_json_dict(structured_content)
    payload = as_json_dict(envelope["result"])
    result = as_json_dict(payload["result"])
    impact = as_json_dict(result["impact"])
    analysis = as_json_dict(impact["analysis"])
    assert payload["operation"] == "explain"
    assert analysis["profile"] == "contract"
    assert result["composed_from"] == ["impact", "neighbors", "slice"]
    assert result["heuristics_used"] is False


def test_code_map_explain_propagates_profile_to_composed_neighbors(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import index_query_traversal

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n",
        encoding="utf-8",
    )
    build_code_map_for_test(tools)
    original_neighbors = index_query_traversal.neighbors
    seen_profiles: list[str] = []

    def capture_neighbors(
        connection: sqlite3.Connection,
        selector: str,
        direction: str = "both",
        depth: int = 1,
        limit: int = 500,
        profile: str = "release",
    ) -> JsonObject:
        seen_profiles.append(profile)
        return original_neighbors(connection, selector, direction, depth, limit, profile)

    monkeypatch.setattr(index_query_traversal, "neighbors", capture_neighbors)

    result = tools.code_map_query(
        operation="explain",
        selector="function:target",
        profile="contract",
        refresh="never",
    )

    assert seen_profiles == ["contract", "contract"]
    impact = as_json_dict(result.result["impact"])
    analysis = as_json_dict(impact["analysis"])
    assert analysis["profile"] == "contract"

"""Code Map query response bounds and injected safety-fault contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contextunity.core.types import JsonDict
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

from contextunity.forge.workspace import code_map_query as code_map_query_owner
from contextunity.forge.workspace.contracts import CodeMapQueryResult
from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_code_map_query_truncates_to_serialized_byte_budget(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)
    oversized_nodes: list[JsonDict] = []
    for index in range(80):
        details: JsonDict = {"text": "x" * 10_000}
        oversized_nodes.append({"id": f"node-{index}", "details": details})
    oversized: JsonDict = {
        "nodes": [*oversized_nodes],
        "edges": [],
        "truncated": False,
    }

    def oversized_query(*_args: object, **_kwargs: object) -> JsonDict:
        return oversized

    monkeypatch.setattr(code_map_query_owner.index_queries, "query", oversized_query)
    monkeypatch.setattr(server, "_get_forge_config", lambda: workspace_config(workspace))

    mcp_result = await server.create_local_mcp().call_tool(
        "code_map_query",
        {"operation": "query", "selector": "example", "limit": 100},
    )

    assert mcp_result.structured_content is not None
    payload = mcp_result.structured_content["result"]
    assert isinstance(payload, dict)
    response = CodeMapQueryResult.model_validate(payload)
    encoded_result = json.dumps(response.result, sort_keys=True, separators=(",", ":")).encode()
    byte_limit = response.result["byte_limit"]

    assert isinstance(byte_limit, int)
    assert len(encoded_result) <= byte_limit
    assert response.result["truncated"] is False
    assert response.result["response_truncated"] is True
    assert response.result["item_limit"] == 100
    assert response.result["omitted_by_group"]
    assert response.result["continuation_hint"]


def test_code_map_query_rejects_malformed_backend_result_with_canonical_name(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)

    def malformed_query(*_args: object, **_kwargs: object) -> list[object]:
        return []

    monkeypatch.setattr(code_map_query_owner.index_queries, "query", malformed_query)

    with pytest.raises(LocalEvidenceInvariantError, match="Code Map returned a non-JSON result"):
        tools.code_map_query(operation="query", selector="example")


def test_code_map_query_rejects_operation_result_that_exceeds_its_contract(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)

    def over_limit_query(*_args: object, **_kwargs: object) -> JsonDict:
        return {"nodes": [{}, {}, {}], "edges": []}

    monkeypatch.setattr(code_map_query_owner.index_queries, "query", over_limit_query)

    with pytest.raises(LocalEvidenceInvariantError, match="exceeded"):
        tools.code_map_query(operation="query", selector="example", limit=2)

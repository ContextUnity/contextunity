"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import (
    build_code_map_for_test,
)

from contextunity.forge.workspace import service
from contextunity.forge.workspace.contracts import (
    CodeMapDiscoveryResponse,
    CodeMapStaleResult,
)
from contextunity.forge.workspace.service import code_map_query

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_discover_indexes_parameters_qualified_calls_decorators_and_literals(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = workspace / "services" / "demo" / "searchable.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def audit_trace(function):
    return function

@audit_trace
def publish(client, rare_parameter: str) -> None:
    client.publish_event("revision_marker", rare_parameter)
""".lstrip(),
        encoding="utf-8",
    )
    build_code_map_for_test(service)

    for query in ("rare_parameter", "client.publish_event", "audit_trace", "revision_marker"):
        response = code_map_query(
            operation="discover",
            query_text=query,
            refresh="never",
        )
        assert isinstance(response, CodeMapStaleResult)
        assert response.index_state == "stale"
        assert response.result_available is True
        assert response.evidence_currentness == "unchecked_source"
        result = CodeMapDiscoveryResponse.model_validate(response.result)
        assert any(candidate.qualname.endswith(".publish") for candidate in result.candidates)

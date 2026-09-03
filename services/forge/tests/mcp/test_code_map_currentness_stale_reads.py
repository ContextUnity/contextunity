"""Code Map stale-read public-seam tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

from contextunity.forge.workspace import code_map_service

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_stale_code_map_reads_return_evidence_while_refresh_runs_out_of_band(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)
    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")

    stale = tools.code_map_query(operation="query", selector="example", refresh="never")
    pending = tools.code_map_query(operation="query", selector="example", refresh="auto")
    stale_inspect = tools.code_map_query(
        operation="inspect", selector="function:example", refresh="never"
    )
    pending_inspect = tools.code_map_query(
        operation="inspect", selector="function:example", refresh="auto"
    )

    assert stale.status == "stale"
    assert stale.index_state == "stale"
    assert stale.result_available is True
    assert stale.result["nodes"]
    assert pending.status == "pending"
    assert pending.index_state == "stale"
    assert pending.result_available is True
    assert pending.result["nodes"]
    assert pending.job_id
    assert stale_inspect.status == "stale"
    assert stale_inspect.result_available is True
    assert stale_inspect.result["source"] is None
    assert stale_inspect.result["source_status"] == "digest_mismatch"
    assert stale_inspect.result["relationships_status"] == "stale"
    assert pending_inspect.status == "pending"
    assert pending_inspect.result_available is True
    assert pending_inspect.result["source"] is None
    assert pending_inspect.result["source_status"] == "digest_mismatch"
    assert pending_inspect.job_id == pending.job_id


def test_refresh_enqueue_failure_never_blocks_a_stale_read(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)
    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")

    def reject_refresh(*_args: object, **_kwargs: object) -> None:
        raise McpWriteContractUnavailableError()

    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", reject_refresh)

    result = tools.code_map_query(operation="query", selector="example", refresh="auto")

    assert result.status == "stale"
    assert result.result_available is True
    assert result.result["nodes"]
    assert result.refresh_warning_code == "MCP_WRITE_CONTRACT_UNAVAILABLE"


def test_code_map_never_opens_legacy_architecture_cache(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    local_workspace = tools.current_workspace()
    legacy = local_workspace.cache_dir / "architecture-index.sqlite"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_bytes(b"not a sqlite database")

    database = build_code_map_for_test(tools)

    assert database.name == "code-map.sqlite"
    assert database.is_file()
    assert legacy.read_bytes() == b"not a sqlite database"

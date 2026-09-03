"""Diff-impact behavior owned separately from other Code Map operations."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict_list
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_code_map_query_diff_impact_reports_changed_paths_without_heuristics(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n",
        encoding="utf-8",
    )
    CanonicalGit.at(workspace).seed_isolated_cli()
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n\n# changed\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)

    result = tools.code_map_query(
        operation="diff-impact",
        depth=1,
        profile="release",
        refresh="never",
    ).result

    assert result["changed_path_count"] == 1
    changes = as_json_dict_list(result["changes"])
    assert changes[0]["path"] == "packages/core/example.py"
    assert result["heuristics_used"] is False

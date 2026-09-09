"""Code Map Git-fingerprint and checkpoint public-seam tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from contextunity.core.types import is_object_dict
from support.workspace_mcp_fixtures import run_git, workspace_config

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

pytest_plugins = ("support.workspace_mcp_fixtures",)


def _owner_only_code_map_database(workspace: Path) -> Path:
    """Create the owner-only cache required by the Code Map build boundary."""
    cache_dir = workspace / ".cache"
    cache_dir.mkdir(mode=0o700)
    return cache_dir / "code-map.sqlite"


def test_large_ignored_non_source_paths_do_not_exhaust_git_fingerprint_bound(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_builder, index_model

    source = workspace / "packages" / "core" / "live.py"
    source.parent.mkdir(parents=True)
    source.write_text("VALUE = 1\n", encoding="utf-8")
    (workspace / ".gitignore").write_text("**/node_modules/\n", encoding="utf-8")
    run_git(workspace, "add", ".gitignore", "packages/core/live.py")
    run_git(workspace, "commit", "-m", "tracked source")
    ignored = workspace / "packages" / "core" / "node_modules" / ("dependency_" + "x" * 96 + ".py")
    ignored.parent.mkdir(parents=True)
    ignored.write_text("VALUE = 2\n", encoding="utf-8")
    monkeypatch.setattr(index_model, "MAX_GIT_STATUS_BYTES", 64)

    database = _owner_only_code_map_database(workspace)
    result = index_builder.build(workspace, database)

    assert result["status"] == "rebuilt"
    assert index_builder.is_current(workspace, database)


def test_code_map_git_prefilter_matches_case_insensitive_source_policy(workspace: Path) -> None:
    from contextunity.forge.workspace.code_map.index_model import worktree_fingerprint

    before = worktree_fingerprint(workspace)
    assert before is not None

    excluded = workspace / "packages" / "NODE_MODULES" / "ignored.py"
    excluded.parent.mkdir(parents=True)
    excluded.write_text("VALUE = 1\n", encoding="utf-8")
    assert worktree_fingerprint(workspace) == before

    source = workspace / "packages" / "ROOT.PY"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    changed = worktree_fingerprint(workspace)
    assert changed is not None
    assert changed != before


def test_root_integration_test_mutation_invalidates_code_map(workspace: Path) -> None:
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace / "tests/integration_inproc/test_runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text("def test_runtime() -> None:\n    return None\n", encoding="utf-8")
    database = _owner_only_code_map_database(workspace)
    index_builder.build(workspace, database)
    assert index_builder.is_current(workspace, database)

    source.write_text("def test_runtime() -> None:\n    assert True\n", encoding="utf-8")

    assert not index_builder.is_current(workspace, database)


def test_root_tests_participate_in_changed_set_routing() -> None:
    from contextunity.forge.workspace.code_map_request import is_code_map_source_path

    assert is_code_map_source_path("tests/integration/test_runtime.py") is True
    assert is_code_map_source_path("tests/integration_inproc/test_runtime.py") is True


def test_git_reads_disable_repository_fsmonitor_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import workspace_git

    captured: list[tuple[list[str], dict[str, str]]] = []

    class PopenCapture:
        pass

    def fake_popen(command: list[str], **kwargs: object) -> PopenCapture:
        environment = kwargs.get("env")
        assert is_object_dict(environment)
        typed_environment: dict[str, str] = {}
        for key, value in environment.items():
            assert isinstance(key, str)
            assert isinstance(value, str)
            typed_environment[key] = value
        captured.append((list(command), typed_environment))
        return PopenCapture()

    def empty_process_output(*_args: object, **_kwargs: object) -> bytes:
        return b""

    monkeypatch.setattr(workspace_git.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(workspace_git, "_read_bounded_process", empty_process_output)

    workspace_git.run_git(tmp_path, "status", "--porcelain=v1", "-z")

    command, env = captured[0]
    assert "core.fsmonitor=false" in command
    assert "core.untrackedCache=false" in command
    assert f"core.hooksPath={os.devnull}" in command
    assert "GIT_DIR" not in env
    assert env.get("GIT_OPTIONAL_LOCKS") == "0"


def test_checkpoint_git_status_is_rejected_during_bounded_capture(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import code_map_request
    from contextunity.forge.workspace import service as tools

    for index in range(8):
        path = workspace / "docs" / f"very-long-untracked-document-{index}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text("# bounded\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    monkeypatch.setattr(code_map_request, "_MAX_CHANGED_SET_GIT_BYTES", 64)

    with pytest.raises(LocalEvidenceUnavailableError, match="bounded readable"):
        tools.session_checkpoint(refresh_code_map="skip", refresh_docs="skip")


def test_code_map_git_capture_rejects_eligible_output_over_budget(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import index_model

    source = workspace / "packages" / ("eligible_" + "x" * 96 + ".py")
    source.parent.mkdir()
    source.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(index_model, "MAX_GIT_STATUS_BYTES", 32)

    with pytest.raises(LocalEvidenceUnavailableError, match="changed set exceeds"):
        index_model.worktree_fingerprint(workspace)


def test_ignored_eligible_source_mutation_invalidates_code_map(workspace: Path) -> None:
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace / "services" / "ignored.py"
    source.parent.mkdir()
    (workspace / ".gitignore").write_text("services/ignored.py\n", encoding="utf-8")
    source.write_text("VALUE = 1\n", encoding="utf-8")
    database = _owner_only_code_map_database(workspace)
    index_builder.build(workspace, database)
    assert index_builder.is_current(workspace, database)

    source.write_text("VALUE = 2\n", encoding="utf-8")

    assert not index_builder.is_current(workspace, database)

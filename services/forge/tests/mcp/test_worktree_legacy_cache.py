"""Public worktree-list coverage for legacy cache compatibility."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import same_common_dir_git, workspace_config

from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse


def test_worktree_list_keeps_legacy_cache_without_manifest_uninitialized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A legacy cache remains uninitialized and a manifest symlink fails closed."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, worktree_service
    from contextunity.forge.workspace import service as tools

    root = tmp_path / "current"
    sibling = tmp_path / "legacy-linked"
    common_dir = tmp_path / "common"
    root.mkdir()
    sibling.mkdir()
    common_dir.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((root, sibling), common_dir),
    )
    config = workspace_config(root)
    monkeypatch.setattr(tools, "get_config", lambda: config)
    monkeypatch.setattr(worktree_service, "get_config", lambda: config)
    current = tools.current_workspace()
    legacy_id = hashlib.sha256(f"{sibling}\0{common_dir}".encode()).hexdigest()[:24]
    legacy_cache = current.cache_dir.parent / legacy_id
    legacy_cache.mkdir(mode=0o700)
    marker = legacy_cache / ".workspace-instance"
    marker.write_text("legacy\n", encoding="utf-8")
    marker.chmod(0o600)

    listed = tools.worktree(action="list")
    assert isinstance(listed, WorktreeListResponse)

    entries = {entry.root: entry for entry in listed.worktrees}
    assert entries[str(root)].state == "active"
    assert entries[str(sibling)].state == "uninitialized"
    assert not entries[str(sibling)].jobs_store_present
    assert not entries[str(sibling)].code_map.present
    assert marker.exists()
    assert not (legacy_cache / "workspace-manifest.json").exists()

    (legacy_cache / "workspace-manifest.json").symlink_to(root / "outside-manifest")

    with pytest.raises(ConfigurationError, match="Forge workspace manifest is unsafe"):
        tools.worktree(action="list")

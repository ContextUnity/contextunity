"""Public worktree discovery isolates repositories sharing one cache root."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from contextunity.core.exceptions import ConfigurationError
from support.workspace_mcp_fixtures import configure_workspace_environment, same_common_dir_git

from contextunity.forge.workspace import identity, service, workspace_manifest
from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_public_worktree_list_isolates_repositories_in_shared_cache(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each repository can list its own cache without touching its neighbor's files."""
    foreign = workspace.parent / "foreign"
    foreign.mkdir()
    (foreign / ".git").mkdir()
    caches: dict[Path, tuple[str, Path, bytes]] = {}
    for root in (workspace, foreign):
        with monkeypatch.context() as patch:
            patch.setattr(identity, "run_git", same_common_dir_git((root,), root / ".git"))
            current = identity.resolve_workspace_root(root, cache_root=root.parent / ".cache")
            manifest = current.cache_dir / "workspace-manifest.json"
            caches[root] = (current.workspace_id, manifest, manifest.read_bytes())

    for root in (workspace, foreign):
        with monkeypatch.context() as patch:
            patch.setattr(identity, "run_git", same_common_dir_git((root,), root / ".git"))
            configure_workspace_environment(root, patch)
            listed = service.worktree(action="list")
            assert isinstance(listed, WorktreeListResponse)
            assert [(item.workspace_id, item.root, item.state) for item in listed.worktrees] == [
                (caches[root][0], str(root), "active")
            ]

    for _workspace_id, manifest, contents in caches.values():
        assert manifest.read_bytes() == contents


@pytest.mark.parametrize("identity_field", ("device", "inode"))
def test_public_worktree_list_ignores_previous_common_directory_generation(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, identity_field: str
) -> None:
    """A valid prior-repository manifest at the same root is not a current duplicate."""
    monkeypatch.setattr(identity, "run_git", same_common_dir_git((workspace,), workspace / ".git"))
    current = service.current_workspace()
    common = current.common_dir_identity
    assert common is not None
    previous_common = (
        replace(common, device=common.device + 1)
        if identity_field == "device"
        else replace(common, inode=common.inode + 1)
    )
    previous = replace(
        current,
        workspace_id="0" * 24,
        cache_dir=current.cache_dir.parent / ("0" * 24),
        common_dir_identity=previous_common,
        instance_token="previous-instance",
    )
    previous.cache_dir.mkdir(mode=0o700)
    workspace_manifest.write_workspace_manifest(previous)
    previous_manifest = previous.cache_dir / "workspace-manifest.json"
    before = previous_manifest.read_bytes()

    listed = service.worktree(action="list")

    assert isinstance(listed, WorktreeListResponse)
    assert [(item.workspace_id, item.state) for item in listed.worktrees] == [
        (current.workspace_id, "active")
    ]
    assert previous_manifest.read_bytes() == before


def test_public_worktree_list_rejects_duplicate_current_repository_manifest(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Filtering foreign records cannot admit ambiguous current-repository roots."""
    monkeypatch.setattr(identity, "run_git", same_common_dir_git((workspace,), workspace / ".git"))
    current = service.current_workspace()
    duplicate = replace(
        current, workspace_id="0" * 24, cache_dir=current.cache_dir.parent / ("0" * 24)
    )
    duplicate.cache_dir.mkdir(mode=0o700)
    workspace_manifest.write_workspace_manifest(duplicate)

    with pytest.raises(ConfigurationError, match="identity is ambiguous"):
        service.worktree(action="list")

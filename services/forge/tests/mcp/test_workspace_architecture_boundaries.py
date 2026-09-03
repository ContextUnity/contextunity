"""Import-direction boundaries for workspace owners and public facades."""

from __future__ import annotations

from pathlib import Path


def test_workspace_owner_import_boundaries_have_no_facade_cycles() -> None:
    """Owner modules do not import the facades that they compose."""
    from contextunity.forge.workspace import identity, worktree_contracts

    workspace = Path(__file__).parents[2] / "src/contextunity/forge/workspace"
    forbidden = {
        "workspace_git.py": ("identity", "code_map_query"),
        "workspace_manifest.py": ("identity",),
        "worktree_discovery.py": ("identity",),
        "ast_alias.py": ("service",),
        "code_map_aliases.py": ("service",),
    }
    for name, owners in forbidden.items():
        source = (workspace / name).read_text(encoding="utf-8")
        for owner in owners:
            assert f".{owner} import" not in source
            assert f"import {owner}" not in source
    assert "from .worktree_contracts import LocalWorkspace" in (
        workspace / "ast_alias.py"
    ).read_text(encoding="utf-8")
    assert identity.CommonDirectoryIdentity is worktree_contracts.CommonDirectoryIdentity
    assert identity.LocalWorkspace is worktree_contracts.LocalWorkspace
    assert identity.WorkspaceManifest is worktree_contracts.WorkspaceManifest
    identity_source = (workspace / "identity.py").read_text(encoding="utf-8")
    manifest_source = (workspace / "workspace_manifest.py").read_text(encoding="utf-8")
    assert "def workspace_cache_directory" not in identity_source
    assert "def workspace_cache_directory" in manifest_source
    assert "_git_runner" not in (workspace / "worktree_discovery.py").read_text(encoding="utf-8")

"""Real Git worktree resolution evidence for the local MCP CLI."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.forge_mcp


@pytest.mark.integration
@pytest.mark.parametrize("worktree_kind", ["canonical", "linked"])
def test_local_mcp_workspace_root_accepts_only_contained_readable_git_worktrees(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, worktree_kind: str
) -> None:
    from contextunity.cli.local import runtime_env

    invocation = tmp_path / "invocation"
    invocation.mkdir()
    monkeypatch.chdir(invocation)
    if worktree_kind == "canonical":
        subprocess.run(["git", "init", "--quiet", str(invocation)], check=True)
        assert runtime_env.resolve_local_mcp_workspace_root() == invocation.resolve()
        return
    primary = tmp_path / "primary"
    primary.mkdir()
    subprocess.run(["git", "init", "--quiet", str(primary)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(primary),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "commit",
            "--allow-empty",
            "-m",
            "initial",
        ],
        check=True,
    )
    monkeypatch.chdir(tmp_path)
    invocation.rmdir()
    subprocess.run(["git", "-C", str(primary), "worktree", "add", "--detach", str(invocation), "HEAD"], check=True)
    monkeypatch.chdir(invocation)
    assert runtime_env.resolve_local_mcp_workspace_root() == invocation.resolve()

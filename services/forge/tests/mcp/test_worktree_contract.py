"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import (
    same_common_dir_git,
    workspace_config,
)

from contextunity.forge.workspace import (
    worktree_service,
)
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
)
from contextunity.forge.workspace.worktree_contracts import WorktreeRequest

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_worktree_init_replacement_generation_fails_before_cache_or_manifest_write(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The generation captured during discovery fences the later cache bind."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "sibling"
    sibling.mkdir()
    common_dir = workspace / ".git"
    monkeypatch.setattr(identity, "run_git", same_common_dir_git((workspace, sibling), common_dir))
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    current = tools.current_workspace()
    expected_cache = (
        workspace.parent
        / ".cache"
        / "contextunity"
        / "workspaces"
        / hashlib.sha256(f"{sibling}\0{common_dir}".encode()).hexdigest()[:24]
    )
    resolve = identity.resolve_workspace_root

    common_dir_identity = current.common_dir_identity
    assert common_dir_identity is not None

    def replace_before_bind(
        root: Path,
        *,
        cache_root: Path,
        expected_common_dir_identity: identity.CommonDirectoryIdentity | None,
    ) -> identity.LocalWorkspace:
        assert expected_common_dir_identity == common_dir_identity

        def replaced_common_directory_identity(path: Path) -> identity.CommonDirectoryIdentity:
            return identity.CommonDirectoryIdentity(
                path=path,
                device=common_dir_identity.device,
                inode=common_dir_identity.inode + 1,
            )

        monkeypatch.setattr(
            identity,
            "common_directory_identity",
            replaced_common_directory_identity,
        )
        return resolve(
            root,
            cache_root=cache_root,
            expected_common_dir_identity=expected_common_dir_identity,
        )

    monkeypatch.setattr(worktree_service, "resolve_workspace_root", replace_before_bind)
    with pytest.raises(ConfigurationError, match="generation"):
        tools.worktree(action="init", path=str(sibling))

    assert not expected_cache.exists()


@pytest.mark.parametrize("mutation", ("mode", "nlink", "root", "common_dir"))
@pytest.mark.parametrize(
    "reader",
    ("workspace_manifest", "read_workspace_manifest", "workspace_from_manifest", "discovery"),
)
def test_versioned_worktree_manifest_rejects_unsafe_identity_across_readers(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
    reader: str,
) -> None:
    """Every manifest reader rejects unsafe inode metadata and noncanonical paths."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    runner = same_common_dir_git((workspace,), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    current = tools.current_workspace()
    manifest = current.cache_dir / "workspace-manifest.json"
    if mutation == "mode":
        manifest.chmod(0o640)
    elif mutation == "nlink":
        os.link(manifest, manifest.with_name("workspace-manifest-link.json"))
    else:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        payload[mutation] = f"{payload[mutation]}/."
        manifest.write_text(
            json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n",
            encoding="utf-8",
        )

    with pytest.raises(ConfigurationError):
        if reader == "workspace_manifest":
            identity.workspace_manifest(current)
        elif reader == "read_workspace_manifest":
            identity.read_workspace_manifest(workspace.parent / ".cache", current.workspace_id)
        elif reader == "workspace_from_manifest":
            identity.workspace_from_manifest(workspace.parent / ".cache", current.workspace_id)
        else:
            identity.discover_workspaces(current, cache_root=workspace.parent / ".cache")


def test_worktree_rejects_irrelevant_and_foreign_action_fields(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import ValidationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    for payload in (
        {"action": "list", "workspace_id": "0" * 24},
        {"action": "diff", "workspace_id": "0" * 24, "other_workspace_id": "0" * 24},
        {"action": "diff", "workspace_id": "0" * 24, "other_workspace_id": "1" * 24, "limit": 1.0},
        {"action": "purge", "path": "/tmp/foreign", "workspace_id": "0" * 24},
    ):
        with pytest.raises(ValidationError):
            WorktreeRequest.model_validate(payload)

    foreign = workspace.parent / "foreign"
    foreign.mkdir()
    monkeypatch.setattr(identity, "run_git", same_common_dir_git((workspace,), workspace / ".git"))
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    with pytest.raises(LocalEvidenceInvalidArgumentError):
        tools.worktree(action="init", path=str(foreign))


@pytest.mark.parametrize("action", ("init", "purge"))
def test_worktree_mutations_require_a_write_contract_before_discovery(
    action: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    class ContractMismatch(Exception):
        pass

    def reject() -> None:
        raise ContractMismatch()

    def reject_discovery(*_args: object, **_kwargs: object) -> bytes:
        pytest.fail("write-contract mismatch must not discover worktrees")

    monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", reject)
    monkeypatch.setattr(identity, "run_git", reject_discovery)

    with pytest.raises(ContractMismatch):
        if action == "init":
            tools.worktree(action="init")
        else:
            tools.worktree(action="purge", workspace_id="0" * 24)


def test_worktree_rejects_unsafe_manifest_and_malformed_porcelain(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    runner = same_common_dir_git((workspace,), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    current = tools.current_workspace()
    manifest = current.cache_dir / "workspace-manifest.json"
    manifest.unlink()
    manifest.symlink_to(workspace / "outside-manifest")

    with pytest.raises(ConfigurationError):
        tools.worktree(action="list")

    manifest.unlink()
    identity.resolve_workspace_root(workspace, cache_root=workspace.parent / ".cache")

    def malformed(path: Path, *args: str, **kwargs: object) -> bytes:
        if args == ("worktree", "list", "--porcelain", "-z"):
            return b"worktree " + str(workspace).encode() + b"\0broken\0\0"
        return runner(path, *args, **kwargs)

    monkeypatch.setattr(identity, "run_git", malformed)
    with pytest.raises(ConfigurationError):
        tools.worktree(action="list")

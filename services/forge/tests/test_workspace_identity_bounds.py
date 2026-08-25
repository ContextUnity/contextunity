"""Regression coverage for workspace cache identity discovery bounds."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest


def _same_common_dir_runner(roots: tuple[Path, ...], common_dir: Path):
    canonical_roots = tuple(root.resolve() for root in roots)

    def run(path: Path, *args: str, **_kwargs: object) -> bytes:
        root = Path(path).resolve()
        if args == ("worktree", "list", "--porcelain", "-z"):
            assert root in {*canonical_roots, common_dir.resolve()}
            return b"".join(
                b"worktree " + str(item).encode() + b"\0HEAD " + b"0" * 40 + b"\0\0"
                for item in canonical_roots
            )
        assert root in canonical_roots
        if args == ("rev-parse", "--show-toplevel"):
            return f"{root}\n".encode()
        if args == ("rev-parse", "--git-common-dir"):
            return f"{common_dir}\n".encode()
        raise AssertionError(f"unexpected Git argv: {args}")

    return run


def _current_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from contextunity.forge.workspace import identity, workspace_git

    root = tmp_path / "current"
    root.mkdir()
    common_dir = tmp_path / "common"
    common_dir.mkdir()
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(workspace_git, "run_git", _same_common_dir_runner((root,), common_dir))
    return identity.resolve_workspace_root(root, cache_root=cache_root), cache_root


def _controlled_entries(*names: str):
    class Entry:
        def __init__(self, name: str) -> None:
            self.name = name

    class Entries:
        def __enter__(self) -> "Entries":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def __iter__(self):
            for name in names:
                yield Entry(name)
            raise AssertionError("cache discovery scanned past its item bound")

    return Entries


@pytest.mark.parametrize("production_caller", (False, True))
def test_workspace_discovery_rejects_cache_directory_modes_wider_than_0700(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, production_caller: bool
) -> None:
    """Direct discovery and the real list caller reject group-readable cache state."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity

    current, cache_root = _current_workspace(tmp_path, monkeypatch)
    current.cache_dir.chmod(0o750)

    if production_caller:
        from contextunity.forge.workspace import worktree_service as service

        monkeypatch.setattr(service, "_workspace", lambda: current)
        monkeypatch.setattr(service, "_cache_root", lambda: cache_root)
        with pytest.raises(ConfigurationError, match="cache directory is unsafe"):
            service.worktree(action="list")
    else:
        with pytest.raises(ConfigurationError, match="cache directory is unsafe"):
            identity.discover_workspaces(current, cache_root=cache_root)


def test_worktree_list_ignores_aba_forged_manifest_during_descriptor_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pathname ABA cannot admit a forged manifest while listing worktrees."""
    from contextunity.forge.workspace import workspace_manifest, worktree_service
    from contextunity.forge.workspace.worktree_contracts import (
        WorkspaceManifest,
        WorktreeListResponse,
    )

    current, cache_root = _current_workspace(tmp_path, monkeypatch)
    forged = tmp_path / "forged-cache"
    displaced = tmp_path / "displaced-cache"
    original_manifest = current.cache_dir / "workspace-manifest.json"
    original_manifest_bytes = original_manifest.read_bytes()
    forged_root = tmp_path / "forged-root"
    forged_root.mkdir()
    forged_manifest = json.loads(original_manifest_bytes)
    forged_manifest["root"] = str(forged_root)
    forged_manifest["instance_token"] = "forged-instance"
    forged.mkdir(mode=0o700)
    (forged / "workspace-manifest.json").write_text(
        json.dumps(forged_manifest), encoding="utf-8"
    )
    (forged / "workspace-manifest.json").chmod(0o600)
    before = {
        path.name: path.read_bytes()
        for path in current.cache_dir.iterdir()
        if path.is_file()
    }
    read_manifest = workspace_manifest.read_workspace_manifest_from_descriptor
    replaced = False

    def replace_before_descriptor_read(descriptor: int, workspace_id: str) -> WorkspaceManifest:
        nonlocal replaced
        current.cache_dir.replace(displaced)
        forged.replace(current.cache_dir)
        replaced = True
        try:
            return read_manifest(descriptor, workspace_id)
        finally:
            current.cache_dir.replace(forged)
            displaced.replace(current.cache_dir)

    monkeypatch.setattr(
        workspace_manifest,
        "read_workspace_manifest_from_descriptor",
        replace_before_descriptor_read,
    )
    monkeypatch.setattr(worktree_service, "_workspace", lambda: current)
    monkeypatch.setattr(worktree_service, "_cache_root", lambda: cache_root)

    listed = worktree_service.worktree(action="list")

    assert replaced
    assert isinstance(listed, WorktreeListResponse)
    assert [(item.root, item.state) for item in listed.worktrees] == [
        (str(current.root), "active")
    ]
    assert str(forged_root) not in {item.root for item in listed.worktrees}
    assert (current.cache_dir / "workspace-manifest.json").read_bytes() == original_manifest_bytes
    assert {
        path.name: path.read_bytes()
        for path in current.cache_dir.iterdir()
        if path.is_file()
    } == before
    assert not any(path.name.endswith(".purging") for path in current.cache_dir.parent.iterdir())


@pytest.mark.parametrize("reader", ("directory", "manifest"))
@pytest.mark.parametrize(
    ("owner", "mode"),
    ((os.getuid() + 1, 0o700), (os.getuid(), 0o707)),
    ids=("foreign-uid", "world-writable"),
)
def test_workspace_directory_readers_reject_foreign_or_world_accessible_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reader: str, owner: int, mode: int
) -> None:
    """Descriptor-backed directory and manifest readers reject unsafe metadata."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, workspace_manifest

    current, _cache_root = _current_workspace(tmp_path, monkeypatch)
    actual_fstat = identity.os.fstat

    def unsafe_metadata(descriptor: int) -> SimpleNamespace:
        actual_fstat(descriptor)
        return SimpleNamespace(st_mode=stat.S_IFDIR | mode, st_uid=owner)

    monkeypatch.setattr(identity.os, "fstat", unsafe_metadata)

    with pytest.raises(ConfigurationError, match="cache directory is unsafe"):
        if reader == "directory":
            workspace_manifest.open_directory(current.cache_dir)
        else:
            workspace_manifest.read_workspace_manifest_from_directory(
                current.cache_dir, current.workspace_id
            )


def test_workspace_discovery_ignores_canonical_tombstone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retained purge tombstone is not an initialized workspace cache entry."""
    from contextunity.forge.workspace import identity, workspace_git

    current, cache_root = _current_workspace(tmp_path, monkeypatch)
    cache_parent = current.cache_dir.parent
    tombstone = cache_parent / (
        f".{current.workspace_id}."
        f"{hashlib.sha256(current.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    tombstone.mkdir(mode=0o700)
    monkeypatch.setattr(workspace_git, "MAX_DISCOVERED_WORKTREES", 1)

    discovered = identity.discover_workspaces(current, cache_root=cache_root)

    assert [(item.root, item.state) for item in discovered] == [(current.root, "active")]


def test_workspace_discovery_rejects_normal_overflow_without_recovery_before_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second normal entry is rejected before its descriptor can be opened."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, workspace_git

    current, cache_root = _current_workspace(tmp_path, monkeypatch)
    overflow = "f" * 24
    (current.cache_dir.parent / overflow).mkdir(mode=0o700)
    monkeypatch.setattr(workspace_git, "MAX_DISCOVERED_WORKTREES", 1)
    actual_scandir = identity.os.scandir
    actual_open = identity.os.open

    def controlled_scandir(path: int | str | Path):
        if isinstance(path, int):
            return _controlled_entries(current.cache_dir.name, overflow)()
        return actual_scandir(path)

    def reject_overflow_open(
        path: str | Path, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        if path == overflow:
            raise AssertionError("cache discovery opened an excess workspace entry")
        if dir_fd is None:
            return actual_open(path, flags, mode)
        return actual_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(identity.os, "scandir", controlled_scandir)
    monkeypatch.setattr(identity.os, "open", reject_overflow_open)

    with pytest.raises(ConfigurationError, match="workspace item bound"):
        identity.discover_workspaces(current, cache_root=cache_root)


def test_workspace_common_directory_replacement_rejects_expected_generation_before_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-path common-directory replacement cannot reuse the prior cache identity."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity

    current, cache_root = _current_workspace(tmp_path, monkeypatch)
    common_dir = current.common_dir
    assert common_dir is not None
    common_dir.replace(tmp_path / "former-common")
    common_dir.mkdir()
    fresh_cache = cache_root / "fresh"

    assert not identity.workspace_instance_is_current(current)
    with pytest.raises(ConfigurationError, match="expected generation"):
        identity.resolve_workspace_root(
            current.root,
            cache_root=fresh_cache,
            expected_common_dir_identity=current.common_dir_identity,
        )
    assert not fresh_cache.exists()


def test_workspace_root_replacement_is_not_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-path worktree replacement cannot retain the prior identity."""
    from contextunity.forge.workspace import identity

    current, _cache_root = _current_workspace(tmp_path, monkeypatch)
    current.root.replace(tmp_path / "former-root")
    current.root.mkdir()

    assert not identity.workspace_instance_is_current(current)


def test_workspace_discovery_does_not_retain_identity_git_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One identity test's Git runner cannot leak into the next discovery caller."""
    from contextunity.forge.workspace import identity, workspace_git

    root = tmp_path / "current"
    root.mkdir()
    common_dir = tmp_path / "common"
    common_dir.mkdir()
    cache_root = tmp_path / "cache"
    patched_runner = _same_common_dir_runner((root,), common_dir)
    with monkeypatch.context() as patch:
        patch.setattr(workspace_git, "run_git", patched_runner)
        current = identity.resolve_workspace_root(root, cache_root=cache_root)
        assert identity.discover_workspaces(current, cache_root=cache_root)

    canonical_calls: list[tuple[str, ...]] = []

    def canonical_runner(path: Path, *args: str, **kwargs: object) -> bytes:
        canonical_calls.append(args)
        return patched_runner(path, *args, **kwargs)

    monkeypatch.setattr(workspace_git, "run_git", canonical_runner)

    assert identity.discover_workspaces(current, cache_root=cache_root)
    assert ("worktree", "list", "--porcelain", "-z") in canonical_calls


def test_worktree_list_keeps_legacy_cache_without_manifest_uninitialized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A legacy cache must not block an uninitialized same-common-dir worktree."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, workspace_git, worktree_service
    from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse

    root = tmp_path / "current"
    sibling = tmp_path / "legacy-linked"
    common_dir = tmp_path / "common"
    cache_root = tmp_path / "cache"
    root.mkdir()
    sibling.mkdir()
    common_dir.mkdir()
    monkeypatch.setattr(
        workspace_git,
        "run_git",
        _same_common_dir_runner((root, sibling), common_dir),
    )
    current = identity.resolve_workspace_root(root, cache_root=cache_root)
    legacy_id = hashlib.sha256(f"{sibling}\0{common_dir}".encode()).hexdigest()[:24]
    legacy_cache = current.cache_dir.parent / legacy_id
    legacy_cache.mkdir(mode=0o700)
    marker = legacy_cache / ".workspace-instance"
    marker.write_text("legacy\n", encoding="utf-8")
    marker.chmod(0o600)
    monkeypatch.setattr(worktree_service, "_workspace", lambda: current)
    monkeypatch.setattr(worktree_service, "_cache_root", lambda: cache_root)

    listed = worktree_service.worktree(action="list")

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
        worktree_service.worktree(action="list")


def test_workspace_owner_import_boundaries_have_no_facade_cycles() -> None:
    """Kill owner-to-facade imports that recreate the workspace SCCs."""
    from contextunity.forge.workspace import identity, worktree_contracts

    workspace = Path(__file__).parents[1] / "src/contextunity/forge/workspace"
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

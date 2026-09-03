"""Regression coverage for workspace cache identity discovery bounds."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from contextunity.forge.workspace.worktree_contracts import (
    WorktreeInitResponse,
    WorktreeListResponse,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_configured_workspace_identity_rejects_symlink_alias(
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    """The configured identity boundary rejects a symlink alias to a checkout."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.workspace.identity import resolve_workspace

    primary, _linked = isolated_git_worktrees
    alias = primary.parent / "primary-alias"
    alias.symlink_to(primary, target_is_directory=True)

    with pytest.raises(ConfigurationError, match="canonical.*symlinks"):
        resolve_workspace(
            ForgeConfig(
                monorepo_root=str(alias),
                workspace_root=str(primary.parent),
                local_evidence_cache_root=str(primary.parent / "workspace-cache"),
            ),
            cache_root=primary.parent / "workspace-cache",
        )


def test_low_level_workspace_discovery_rejects_cache_directory_modes_wider_than_0700(
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    """Low-level descriptor boundary: discovery rejects group-readable cache state."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, service

    primary, _linked = isolated_git_worktrees
    current = service.current_workspace()
    current.cache_dir.chmod(0o750)

    with pytest.raises(ConfigurationError, match="cache directory is unsafe"):
        identity.discover_workspaces(current, cache_root=primary.parent / ".cache")


def test_low_level_descriptor_aba_does_not_admit_a_forged_manifest(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Low-level descriptor boundary: a pathname ABA cannot admit forged metadata."""
    from contextunity.forge.workspace import service, workspace_manifest
    from contextunity.forge.workspace.worktree_contracts import WorkspaceManifest

    primary, _linked = isolated_git_worktrees
    current = service.current_workspace()
    forged = primary.parent / "forged-cache"
    displaced = primary.parent / "displaced-cache"
    original_manifest = current.cache_dir / "workspace-manifest.json"
    original_manifest_bytes = original_manifest.read_bytes()
    forged_root = primary.parent / "forged-root"
    forged_root.mkdir()
    forged_manifest = json.loads(original_manifest_bytes)
    forged_manifest["root"] = str(forged_root)
    forged_manifest["instance_token"] = "forged-instance"
    forged.mkdir(mode=0o700)
    (forged / "workspace-manifest.json").write_text(json.dumps(forged_manifest), encoding="utf-8")
    (forged / "workspace-manifest.json").chmod(0o600)
    cache_files = (path for path in current.cache_dir.iterdir() if path.is_file())
    before = {path.name: path.read_bytes() for path in cache_files}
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
    listed = service.worktree(action="list")

    assert replaced
    assert isinstance(listed, WorktreeListResponse)
    assert [(item.root, item.state) for item in listed.worktrees] == [
        (str(_linked), "uninitialized"),
        (str(current.root), "active"),
    ]
    assert str(forged_root) not in {item.root for item in listed.worktrees}
    assert (current.cache_dir / "workspace-manifest.json").read_bytes() == original_manifest_bytes
    assert {
        path.name: path.read_bytes() for path in current.cache_dir.iterdir() if path.is_file()
    } == before
    assert not any(path.name.endswith(".purging") for path in current.cache_dir.parent.iterdir())


@pytest.mark.parametrize("reader", ("directory", "manifest"))
@pytest.mark.parametrize(
    ("owner", "mode"),
    ((os.getuid() + 1, 0o700), (os.getuid(), 0o707)),
    ids=("foreign-uid", "world-writable"),
)
def test_low_level_workspace_directory_readers_reject_unsafe_metadata(
    isolated_git_worktrees: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    reader: str,
    owner: int,
    mode: int,
) -> None:
    """Low-level descriptor boundary: readers reject unsafe directory metadata."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, service, workspace_manifest

    current = service.current_workspace()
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
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    """A retained purge tombstone is not an initialized workspace cache entry."""
    from contextunity.forge.workspace import service

    primary, linked = isolated_git_worktrees
    current = service.current_workspace()
    cache_parent = current.cache_dir.parent
    tombstone = cache_parent / (
        f".{current.workspace_id}."
        f"{hashlib.sha256(current.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    tombstone.mkdir(mode=0o700)

    listed = service.worktree(action="list")

    assert isinstance(listed, WorktreeListResponse)
    assert [(item.root, item.state) for item in listed.worktrees] == [
        (str(linked), "uninitialized"),
        (str(primary), "active"),
    ]


def test_worktree_list_rejects_purge_tombstone_overflow_before_open(
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    """The public list action rejects a second real purge tombstone."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import service

    current = service.current_workspace()
    cache_parent = current.cache_dir.parent
    first = cache_parent / f".{current.workspace_id}.{'a' * 24}.purging"
    overflow = cache_parent / f".{'b' * 24}.{'c' * 24}.purging"
    first.mkdir(mode=0o700)
    overflow.mkdir(mode=0o700)

    with pytest.raises(ConfigurationError, match="purge tombstone bound"):
        service.worktree(action="list")


def test_workspace_discovery_rejects_normal_overflow_without_recovery_before_open(
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    """The public list action rejects a real workspace cache item overflow."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import service

    current = service.current_workspace()
    for index in range(128):
        (current.cache_dir.parent / f"{index:024x}").mkdir(mode=0o700)

    with pytest.raises(ConfigurationError, match="workspace item bound"):
        service.worktree(action="list")


@pytest.mark.parametrize("replacement", ("common-directory", "root"))
def test_worktree_service_rejects_replaced_workspace_generation(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, replacement: str
) -> None:
    """Public worktree discovery fails closed after a root or common-dir replacement."""
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    primary, linked = isolated_git_worktrees
    if replacement == "root":
        from support.workspace_mcp_fixtures import configure_workspace_environment

        configure_workspace_environment(linked, monkeypatch)
    current = service.current_workspace()
    sibling = primary if replacement == "root" else linked
    initialized = service.worktree(action="init", path=str(sibling))

    assert isinstance(initialized, WorktreeInitResponse)
    assert initialized.worktree.root == str(sibling)
    if replacement == "common-directory":
        common_dir = current.common_dir
        assert common_dir is not None
        common_dir.replace(primary.parent / "former-common")
        common_dir.mkdir()
    else:
        current.root.replace(primary.parent / "former-root")
        current.root.mkdir()

    with pytest.raises(
        LocalEvidenceUnavailableError,
        match="bounded readable canonical Git worktree",
    ):
        service.worktree(action="list")


@pytest.mark.parametrize(
    "replacement",
    ("common-directory", "malformed-common-directory", "root"),
)
def test_low_level_workspace_instance_predicate_rejects_replacement(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, replacement: str
) -> None:
    """Low-level instance predicate rejects a replaced root or common directory."""
    from contextunity.forge.workspace import identity, service

    primary, linked = isolated_git_worktrees
    if replacement == "root":
        from support.workspace_mcp_fixtures import configure_workspace_environment

        configure_workspace_environment(linked, monkeypatch)
    current = service.current_workspace()
    if replacement in {"common-directory", "malformed-common-directory"}:
        common_dir = current.common_dir
        assert common_dir is not None
        common_dir.replace(primary.parent / "former-common")
        if replacement == "common-directory":
            common_dir.mkdir()
        else:
            common_dir.write_text("not a directory", encoding="utf-8")
    else:
        current.root.replace(primary.parent / "former-root")
        current.root.mkdir()

    assert not identity.workspace_instance_is_current(current)


def test_workspace_instance_predicate_preserves_unbound_legacy_workspace() -> None:
    """Unbound legacy workspaces remain current without revalidation metadata."""
    from contextunity.forge.workspace.identity import LocalWorkspace, workspace_instance_is_current

    workspace = LocalWorkspace(
        root=Path("/workspace"),
        workspace_root=Path("/"),
        cache_dir=Path("/cache"),
        workspace_id="legacy-workspace",
    )

    assert workspace_instance_is_current(workspace)


@pytest.mark.parametrize(
    ("has_common_dir", "has_common_dir_identity", "has_instance_token"),
    (
        (False, False, True),
        (False, True, False),
        (False, True, True),
        (True, False, False),
        (True, False, True),
        (True, True, False),
    ),
)
def test_workspace_instance_predicate_rejects_every_partial_binding(
    isolated_git_worktrees: tuple[Path, Path],
    has_common_dir: bool,
    has_common_dir_identity: bool,
    has_instance_token: bool,
) -> None:
    """Every partial binding is untrusted rather than legacy-compatible."""
    from contextunity.forge.workspace import identity, service

    _primary, _linked = isolated_git_worktrees
    current = service.current_workspace()
    partially_bound = replace(
        current,
        common_dir=current.common_dir if has_common_dir else None,
        common_dir_identity=current.common_dir_identity if has_common_dir_identity else None,
        instance_token=current.instance_token if has_instance_token else "",
    )

    assert not identity.workspace_instance_is_current(partially_bound)


@pytest.mark.asyncio
async def test_worker_stops_when_common_directory_revalidation_is_malformed(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker does not reach standby readiness after malformed identity revalidation."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.jobs import worker
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace import identity, service
    from contextunity.forge.workspace.worktree_contracts import CommonDirectoryIdentity

    class Lock:
        def try_acquire(self) -> bool:
            attempts.append("lock")
            return False

        def release(self) -> None:
            return None

    def malformed_common_directory(_path: Path) -> CommonDirectoryIdentity:
        raise ConfigurationError("Git common directory is malformed")

    primary, _linked = isolated_git_worktrees
    workspace = service.current_workspace()
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    attempts: list[str] = []
    readiness: list[str] = []

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def register_job(*_args: object, **_kwargs: object) -> None:
        return None

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    monkeypatch.setattr(identity, "common_directory_identity", malformed_common_directory)
    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_job)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_job)

    await worker.run_worker(once=False, poll_seconds=0.1, readiness=readiness.append)

    assert primary == workspace.root
    assert attempts == ["lock"]
    assert readiness == []


@pytest.mark.asyncio
async def test_worker_stops_before_readiness_for_partially_bound_workspace(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker does not retain a partially bound workspace as a legacy one."""
    from contextunity.forge.jobs import worker
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace import service

    class Lock:
        def try_acquire(self) -> bool:
            attempts.append("lock")
            if len(attempts) > 1:
                pytest.fail("partially bound worker must stop before retrying its lock")
            return False

        def release(self) -> None:
            return None

    _primary, _linked = isolated_git_worktrees
    current = service.current_workspace()
    workspace = replace(current, common_dir=None)
    repository = ForgeJobRepository(current.cache_dir / "jobs.sqlite3")
    attempts: list[str] = []
    readiness: list[str] = []

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def register_job(*_args: object, **_kwargs: object) -> None:
        return None

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_job)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_job)

    await worker.run_worker(once=False, poll_seconds=0.1, readiness=readiness.append)

    assert attempts == ["lock"]
    assert readiness == []


def test_snapshot_reader_rejects_malformed_common_directory_before_open(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The current-snapshot reader rejects malformed workspace revalidation first."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity, service, snapshot_compare
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
    from contextunity.forge.workspace.worktree_contracts import CommonDirectoryIdentity

    def malformed_common_directory(_path: Path) -> CommonDirectoryIdentity:
        raise ConfigurationError("Git common directory is malformed")

    primary, _linked = isolated_git_worktrees
    workspace = service.current_workspace()
    monkeypatch.setattr(identity, "common_directory_identity", malformed_common_directory)

    with pytest.raises(
        LocalEvidenceUnavailableError,
        match="Active Code Map snapshot workspace was replaced",
    ):
        snapshot_compare.read_snapshot(workspace, require_current=True)

    assert primary == workspace.root


def test_snapshot_reader_rejects_partially_bound_workspace_before_open(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reader rejects partial bindings before opening snapshot descriptors."""
    from typing import Never

    from contextunity.forge.workspace import service, snapshot_compare
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
    from contextunity.forge.workspace.worktree_contracts import LocalWorkspace

    def unexpected_open(_workspace: LocalWorkspace) -> Never:
        pytest.fail("partially bound workspace must not open a snapshot")

    _primary, _linked = isolated_git_worktrees
    current = service.current_workspace()
    workspace = replace(current, common_dir=None)
    monkeypatch.setattr(snapshot_compare, "open_read_only_database", unexpected_open)

    with pytest.raises(
        LocalEvidenceUnavailableError,
        match="Active Code Map snapshot workspace was replaced",
    ):
        snapshot_compare.read_snapshot(workspace, require_current=True)

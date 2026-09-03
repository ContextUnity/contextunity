"""Process-bound authority regressions for orphan workspace purge."""

from __future__ import annotations

import multiprocessing
import os
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing.synchronize import Event
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from support.workspace_mcp_fixtures import (
    create_purge_inventory,
    same_common_dir_git,
    workspace_config,
)

if TYPE_CHECKING:
    from contextunity.forge.jobs.repository import ForgeJobRepository


pytest_plugins = ("support.workspace_mcp_fixtures",)


def _hold_shared_job_store_lease(path: str, ready: Event, release: Event) -> None:
    from contextunity.forge.jobs.store_lock import job_store_lock

    with job_store_lock(Path(path).parent, exclusive=False):
        ready.set()
        assert release.wait(15)


def _queued_orphan_store(cache_dir: Path, workspace_id: str) -> tuple[ForgeJobRepository, str]:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.repository import ForgeJobRepository

    cache_dir.mkdir(mode=0o700)
    repository = ForgeJobRepository(cache_dir / "forge-jobs.sqlite3")
    job = repository.enqueue(
        workspace_id=workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace_id,
        revision="revision-1",
        payload={},
    )
    return repository, job["job_id"]


def test_orphan_purge_rejects_symlinked_worker_fence_before_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import worktree_service
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError
    from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace

    workspace_id = "b" * 24
    cache_dir = tmp_path / workspace_id
    cache_dir.mkdir(mode=0o700)
    outside = tmp_path / "outside.lock"
    outside.write_bytes(b"protected")
    (cache_dir / "forge-jobs-worker.lock").symlink_to(outside)
    record = DiscoveredWorkspace(
        workspace_id=workspace_id,
        root=tmp_path / "orphan-root",
        common_dir=tmp_path,
        instance_token="instance-1",
        state="orphaned",
        cache_dir=cache_dir,
    )

    def allow_effects() -> None:
        return None

    def no_recovery(_cache_parent: Path, _workspace_id: str) -> None:
        return None

    monkeypatch.setattr(worktree_service, "_purge_effect_guard", allow_effects)
    monkeypatch.setattr(worktree_service, "discover_workspace_purge_finalization", no_recovery)
    monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", allow_effects)
    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: (record,))

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="worker fence"):
        worktree_service.worktree(action="purge", workspace_id=workspace_id)

    assert outside.read_bytes() == b"protected"


def test_orphan_purge_readmits_target_after_fence_before_queue_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import worktree_service
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError
    from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace

    workspace_id = "c" * 24
    cache_dir = tmp_path / workspace_id
    _repository, _job_id = _queued_orphan_store(cache_dir, workspace_id)
    database = cache_dir / "forge-jobs.sqlite3"
    before = database.read_bytes()
    orphan = DiscoveredWorkspace(
        workspace_id=workspace_id,
        root=tmp_path / "orphan-root",
        common_dir=tmp_path,
        instance_token="instance-1",
        state="orphaned",
        cache_dir=cache_dir,
    )
    replacement = DiscoveredWorkspace(
        workspace_id=workspace_id,
        root=tmp_path / "replacement-root",
        common_dir=tmp_path,
        instance_token="replacement-instance",
        state="active",
        cache_dir=cache_dir,
    )
    discoveries = 0

    def allow_effects() -> None:
        return None

    def no_recovery(_cache_parent: Path, _workspace_id: str) -> None:
        return None

    def discover() -> tuple[DiscoveredWorkspace, ...]:
        nonlocal discoveries
        discoveries += 1
        return (orphan,) if discoveries == 1 else (replacement,)

    def cache_root() -> Path:
        return tmp_path

    monkeypatch.setattr(worktree_service, "_cache_root", cache_root)
    monkeypatch.setattr(worktree_service, "_purge_effect_guard", allow_effects)
    monkeypatch.setattr(worktree_service, "discover_workspace_purge_finalization", no_recovery)
    monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", allow_effects)
    monkeypatch.setattr(worktree_service, "_discovered_worktrees", discover)

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="orphaned workspace identity"):
        worktree_service.worktree(action="purge", workspace_id=workspace_id)

    assert discoveries == 2
    assert database.read_bytes() == before


def test_orphan_purge_rejects_cache_replacement_after_revalidation_before_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace
    from contextunity.forge.workspace import worktree_service
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError
    from contextunity.forge.workspace.identity import CommonDirectoryIdentity, LocalWorkspace
    from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace

    workspace_id = "d" * 24
    cache_dir = tmp_path / workspace_id
    _repository, job_id = _queued_orphan_store(cache_dir, workspace_id)
    database = cache_dir / "forge-jobs.sqlite3"
    sidecars = (database,)
    database.chmod(0o600)
    lock = cache_dir / "forge-jobs-worker.lock"
    lock.write_bytes(b"worker-provenance")
    lock.chmod(0o600)
    lock_before = (
        lock.stat().st_ino,
        lock.stat().st_mode & 0o777,
        lock.read_bytes(),
    )
    before = {path: path.read_bytes() for path in sidecars}
    common = tmp_path.stat()
    record = DiscoveredWorkspace(
        workspace_id=workspace_id,
        root=tmp_path / "orphan-root",
        common_dir=tmp_path,
        instance_token="instance-1",
        state="orphaned",
        cache_dir=cache_dir,
    )
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(record.root),
        "common_dir": str(tmp_path),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "cache_dir_device": cache_dir.stat().st_dev,
        "cache_dir_inode": cache_dir.stat().st_ino,
        "instance_token": "instance-1",
    }
    current = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=tmp_path / "current-cache",
        workspace_id="current",
        common_dir=tmp_path,
        common_dir_identity=CommonDirectoryIdentity(
            path=tmp_path, device=common.st_dev, inode=common.st_ino
        ),
    )
    original_open = worktree_service.open_tracked_purge_repository
    retired = tmp_path / "retired-cache"

    def replace_after_revalidation(
        workspace: LocalWorkspace, *, expected_cache_identity: tuple[int, int], directory_fd: int
    ) -> ForgeJobRepository:
        opened = original_open(
            workspace,
            expected_cache_identity=expected_cache_identity,
            directory_fd=directory_fd,
        )
        cache_dir.rename(retired)
        cache_dir.mkdir(mode=0o700)
        (cache_dir / "replacement").write_bytes(b"preserve")
        return opened

    def no_recovery(_cache_parent: Path, _target_workspace_id: str) -> None:
        return None

    def admitted_target(_record: DiscoveredWorkspace) -> AdmittedOrphanWorkspace:
        return target

    monkeypatch.setattr(worktree_service, "_purge_effect_guard", lambda: None)
    monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(worktree_service, "discover_workspace_purge_finalization", no_recovery)
    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: (record,))
    monkeypatch.setattr(worktree_service, "_workspace", lambda: current)
    monkeypatch.setattr(worktree_service, "_purge_target", admitted_target)
    monkeypatch.setattr(
        worktree_service,
        "open_tracked_purge_repository",
        replace_after_revalidation,
    )

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="cache was replaced"):
        worktree_service.worktree(action="purge", workspace_id=workspace_id)

    assert {retired / path.name: (retired / path.name).read_bytes() for path in sidecars} == {
        retired / path.name: value for path, value in before.items()
    }
    retired_lock = retired / lock.name
    assert (
        retired_lock.stat().st_ino,
        retired_lock.stat().st_mode & 0o777,
        retired_lock.read_bytes(),
    ) == lock_before
    assert (cache_dir / "replacement").read_bytes() == b"preserve"
    assert not any(
        (cache_dir / name).exists() for name in (database.name, lock.name, "workspace-cache.lock")
    )
    assert (
        ForgeJobRepository(retired / database.name).status(
            workspace_id=workspace_id, job_id=job_id
        )["state"]
        == "queued"
    )


def test_finalization_restores_replacement_when_cache_changes_before_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_files, workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.repository_purge_inventory import workspace_purge_tombstone_name
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace

    workspace_id = "e" * 24
    cache_dir = tmp_path / workspace_id
    cache_dir.mkdir(mode=0o700)
    common = tmp_path.stat()
    cache = cache_dir.stat()
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(tmp_path / "orphan-root"),
        "common_dir": str(tmp_path),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "cache_dir_device": cache.st_dev,
        "cache_dir_inode": cache.st_ino,
        "instance_token": "instance-1",
    }
    repository = ForgeJobRepository(cache_dir / "forge-jobs.sqlite3")
    admitted = repository.admit_workspace_purge(
        workspace_id=workspace_id, instance_token="instance-1", revision="revision-1"
    )
    claim = repository.claim(workspace_id=workspace_id, owner="worker-1")
    assert claim is not None
    digest = claim["payload"].get("inventory_digest")
    assert isinstance(digest, str)
    repository.bind_plan(claim, plan_digest=digest, items_total=0)
    repository.complete(claim, result_code="workspace_purged")
    lock = cache_dir / "forge-jobs-worker.lock"
    lock.write_bytes(b"worker-provenance")
    lock.chmod(0o600)
    lock_before = (lock.stat().st_ino, lock.stat().st_mode & 0o777, lock.read_bytes())
    retired = tmp_path / "retired-finalization-cache"
    original_rename = workspace_purge_files.os.rename
    replaced = False

    def replace_before_final_rename(
        source: str,
        destination: str,
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
    ) -> None:
        nonlocal replaced
        if not replaced and source == workspace_id:
            replaced = True
            original_rename(
                source,
                retired.name,
                src_dir_fd=src_dir_fd,
                dst_dir_fd=src_dir_fd,
            )
            cache_dir.mkdir(mode=0o700)
            (cache_dir / "replacement").write_bytes(b"preserve")
        original_rename(source, destination, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)

    monkeypatch.setattr(workspace_purge_files.os, "rename", replace_before_final_rename)
    with pytest.raises(ForgeJobHandlerError, match="workspace_target_invalid"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=tmp_path,
            job_id=admitted["job_id"],
        )

    assert (cache_dir / "replacement").read_bytes() == b"preserve"
    assert not (cache_dir / "forge-jobs.sqlite3").exists()
    retired_lock = retired / lock.name
    assert (
        retired_lock.stat().st_ino,
        retired_lock.stat().st_mode & 0o777,
        retired_lock.read_bytes(),
    ) == lock_before
    assert (retired / "forge-jobs.sqlite3").is_file()
    assert not (
        tmp_path
        / workspace_purge_tombstone_name(workspace_id=workspace_id, instance_token="instance-1")
    ).exists()


def test_worktree_purge_tombstone_preserves_same_name_replacement(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner-bound fence must not remove an ABA replacement after tombstoning."""
    from contextunity.forge.jobs import workspace_purge_files
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace,), workspace / ".git"),
    )
    rename = workspace_purge_files.os.rename

    def replace_after_tombstone_rename(
        source: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        destination: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
    ) -> None:
        rename(source, destination, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)
        if source == orphan.cache_dir.name:
            orphan.cache_dir.mkdir(mode=0o700)
            (orphan.cache_dir / "replacement").write_text("preserve", encoding="utf-8")

    monkeypatch.setattr(workspace_purge_files.os, "rename", replace_after_tombstone_rename)
    result = tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert result.action == "purge"
    assert result.workspace_id == orphan.workspace_id
    assert (orphan.cache_dir / "replacement").read_text(encoding="utf-8") == "preserve"


def test_purge_waits_for_live_job_store_lease_before_unlink(tmp_path: Path) -> None:
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace
    from contextunity.forge.jobs.workspace_purge_finalization import finalize_workspace_purge

    workspace_id = "f" * 24
    cache_dir = tmp_path / workspace_id
    cache_dir.mkdir(mode=0o700)
    common = tmp_path.stat()
    cache = cache_dir.stat()
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(tmp_path / "orphan-root"),
        "common_dir": str(tmp_path),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "cache_dir_device": cache.st_dev,
        "cache_dir_inode": cache.st_ino,
        "instance_token": "instance-1",
    }
    database = cache_dir / "forge-jobs.sqlite3"
    repository = ForgeJobRepository(database)
    admitted = repository.admit_workspace_purge(
        workspace_id=workspace_id, instance_token="instance-1", revision="revision-1"
    )
    claim = repository.claim(workspace_id=workspace_id, owner="worker-1")
    assert claim is not None
    digest = claim["payload"].get("inventory_digest")
    assert isinstance(digest, str)
    repository.bind_plan(claim, plan_digest=digest, items_total=0)
    repository.complete(claim, result_code="workspace_purged")

    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    release = context.Event()
    holder = context.Process(
        target=_hold_shared_job_store_lease, args=(str(database), ready, release)
    )
    holder.start()
    assert ready.wait(15)
    purge_deadline = time.monotonic() + 0.2
    try:
        with pytest.raises(ForgeJobHandlerError, match="workspace_purge_request_interrupted"):
            finalize_workspace_purge(
                target,
                cache_parent=tmp_path,
                job_id=admitted["job_id"],
                deadline=purge_deadline,
            )
        assert cache_dir.exists()
        with ThreadPoolExecutor(max_workers=1) as executor:
            cleanup = executor.submit(
                finalize_workspace_purge,
                target,
                cache_parent=tmp_path,
                job_id=admitted["job_id"],
            )
            with pytest.raises(TimeoutError):
                cleanup.result(timeout=0.2)
            assert cache_dir.exists()
            release.set()
            cleanup.result(timeout=15)
    finally:
        release.set()
        holder_deadline = time.monotonic() + 1.0
        holder.join(max(0.0, holder_deadline - time.monotonic()))
        if holder.is_alive():
            holder.terminate()
            holder.join(max(0.0, holder_deadline - time.monotonic()))
        if holder.is_alive():
            holder.kill()
            holder.join(max(0.0, holder_deadline - time.monotonic()))
        assert not holder.is_alive()
        assert holder.exitcode is not None

    assert not cache_dir.exists()

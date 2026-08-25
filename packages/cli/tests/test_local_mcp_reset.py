from __future__ import annotations

import multiprocessing
import os
from multiprocessing.synchronize import Event
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.local import mcp_reset
from contextunity.cli.local.mcp_brain_state import BrainRuntimeInspection
from contextunity.forge.workspace.identity import LocalWorkspace


def _hold_worker_lock(path: str, ready: Event, release: Event) -> None:
    from contextunity.forge.jobs.worker_lock import ForgeWorkerLock

    with ForgeWorkerLock(Path(path), owner_contract="active-process"):
        ready.set()
        assert release.wait(15)


def _configure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, brain: Path | None) -> None:
    runtime = tmp_path / "runtime"
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=tmp_path / "cache",
        workspace_id="workspace-1",
    )
    workspace.cache_dir.mkdir(exist_ok=True)
    forge = SimpleNamespace(
        mcp_brain_sqlite_path=brain,
        mcp_brain_runtime_dir=runtime,
    )
    def config() -> SimpleNamespace:
        return SimpleNamespace(forge=forge)

    def resolved_workspace() -> LocalWorkspace:
        return workspace

    def endpoint() -> str:
        return "127.0.0.1:50151"

    def inspection(_endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
        return {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": str(runtime / "state.json"),
            "validation": "missing",
            "managed_identity": None,
            "borrower_identities": (),
            "linked_process_identities": (),
        }

    def current(_root: Path, _database: Path) -> bool:
        return True

    monkeypatch.setattr(mcp_reset, "get_cli_config", config)
    monkeypatch.setattr(mcp_reset, "resolve_job_workspace", resolved_workspace)
    monkeypatch.setattr(mcp_reset, "local_mcp_brain_url", endpoint)
    monkeypatch.setattr(mcp_reset, "inspect_brain_runtime", inspection)
    monkeypatch.setattr(mcp_reset, "is_current", current)


def test_reset_is_dry_run_then_deletes_only_brain_jobs_and_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated-brain.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    jobs = tmp_path / "cache" / "forge-jobs.sqlite3"
    code_map = tmp_path / "cache" / "code-map.sqlite"
    for main in (brain, jobs):
        main.write_bytes(b"db")
        main.with_name(f"{main.name}-wal").write_bytes(b"wal")
        main.with_name(f"{main.name}-shm").write_bytes(b"shm")
    code_map.write_bytes(b"preserve")

    report = mcp_reset.reset_local_mcp_state(confirmed=False)
    assert brain.exists() and jobs.exists() and code_map.read_bytes() == b"preserve"
    assert any(line.startswith("preserve (current)") for line in report)

    mcp_reset.reset_local_mcp_state(confirmed=True)
    assert not brain.exists() and not jobs.exists()
    assert code_map.read_bytes() == b"preserve"


def test_reset_refuses_missing_isolation_live_runtime_and_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch, tmp_path, None)
    with pytest.raises(RuntimeError, match="explicitly configured"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    def live_identity(_identity: str) -> bool:
        return True

    def live_inspection(_endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
        return {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": "state",
            "validation": "valid",
            "managed_identity": "1:1",
            "borrower_identities": (),
            "linked_process_identities": (),
        }

    monkeypatch.setattr(mcp_reset, "_identity_is_live", live_identity)
    monkeypatch.setattr(mcp_reset, "inspect_brain_runtime", live_inspection)
    with pytest.raises(RuntimeError, match="stopped"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    _configure(monkeypatch, tmp_path, brain)
    def dead_identity(_identity: str) -> bool:
        return False

    monkeypatch.setattr(mcp_reset, "_identity_is_live", dead_identity)
    target = tmp_path / "target"
    target.write_bytes(b"x")
    brain.symlink_to(target)
    with pytest.raises(RuntimeError, match="symlink"):
        mcp_reset.reset_local_mcp_state(confirmed=True)


def test_reset_rejects_jobs_symlink_without_touching_its_owned_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    target = tmp_path / "outside" / "owned-jobs.sqlite3"
    target.parent.mkdir()
    target.write_bytes(b"owned-jobs")
    jobs = tmp_path / "cache" / "forge-jobs.sqlite3"
    jobs.symlink_to(target)

    with pytest.raises(RuntimeError, match="symlink"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    assert jobs.is_symlink()
    assert target.read_bytes() == b"owned-jobs"


def test_reset_missing_targets_are_idempotent_noops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)

    report = mcp_reset.reset_local_mcp_state(confirmed=True)

    assert sum(line.startswith("absent:") for line in report) == 6
    assert not brain.exists()


def test_reset_rejects_live_worker_without_mutating_surviving_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.repository import ForgeJobRepository

    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    jobs = tmp_path / "cache" / "forge-jobs.sqlite3"
    jobs.parent.chmod(0o700)
    repository = ForgeJobRepository(jobs)
    job = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="revision-1",
        payload={},
    )
    protected = [brain, jobs]
    for path in protected:
        if path != jobs:
            path.write_bytes(b"db")
        path.with_name(f"{path.name}-wal").write_bytes(b"wal")
        path.with_name(f"{path.name}-shm").write_bytes(b"shm")
    protected_files = [
        *protected,
        *(path.with_name(f"{path.name}-wal") for path in protected),
        *(path.with_name(f"{path.name}-shm") for path in protected),
    ]
    for path in protected_files:
        path.chmod(0o600)
    before = {path: path.read_bytes() for path in protected_files}
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    release = context.Event()
    holder = context.Process(
        target=_hold_worker_lock,
        args=(str(tmp_path / "cache" / "forge-jobs-worker.lock"), ready, release),
    )
    holder.start()
    assert ready.wait(15)
    try:
        with pytest.raises(RuntimeError, match="Forge jobs worker"):
            mcp_reset.reset_local_mcp_state(confirmed=True)
        assert {path: path.read_bytes() for path in before} == before
        assert repository.status(workspace_id="workspace-1", job_id=job["job_id"])["state"] == "queued"
    finally:
        release.set()
        holder.join(15)
        assert holder.exitcode == 0


def test_reset_rejects_target_replacement_during_fenced_readmission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    brain.write_bytes(b"original")
    replacement = tmp_path / "replacement.sqlite3"
    replacement.write_bytes(b"replacement")
    original_stat = Path.stat
    admissions = 0

    def replace_before_readmission(
        path: Path, *, follow_symlinks: bool = True
    ) -> os.stat_result:
        nonlocal admissions
        if path == brain and not follow_symlinks:
            admissions += 1
            if admissions == 2:
                brain.unlink()
                brain.symlink_to(replacement)
        return original_stat(path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", replace_before_readmission)

    with pytest.raises(RuntimeError, match="symlink"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    assert brain.is_symlink()
    assert replacement.read_bytes() == b"replacement"


def test_reset_rejects_cache_generation_replacement_after_fence_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    jobs = tmp_path / "cache" / "forge-jobs.sqlite3"
    lock = tmp_path / "cache" / "forge-jobs-worker.lock"
    lock.write_bytes(b"worker-provenance")
    lock.chmod(0o600)
    protected = (brain, jobs, jobs.with_name(f"{jobs.name}-wal"), jobs.with_name(f"{jobs.name}-shm"))
    for path in protected:
        path.write_bytes(path.name.encode())
    before = {path: path.read_bytes() for path in protected}
    lock_before = (lock.stat().st_ino, lock.stat().st_mode & 0o777, lock.read_bytes())

    retired = tmp_path / "retired-cache"

    def replace_cache_after_fence(_endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
        del runtime_dir
        lock.parent.rename(retired)
        lock.parent.mkdir(mode=0o700)
        replacement_jobs = lock.parent / jobs.name
        replacement_jobs.write_bytes(b"replacement")
        return {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": "state",
            "validation": "missing",
            "managed_identity": None,
            "borrower_identities": (),
            "linked_process_identities": (),
        }

    monkeypatch.setattr(mcp_reset, "inspect_brain_runtime", replace_cache_after_fence)

    with pytest.raises(RuntimeError, match="cache changed"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    assert brain.read_bytes() == before[brain]
    assert {
        retired / path.name: (retired / path.name).read_bytes() for path in protected[1:]
    } == {retired / path.name: before[path] for path in protected[1:]}
    retired_lock = retired / lock.name
    assert (
        retired_lock.stat().st_ino,
        retired_lock.stat().st_mode & 0o777,
        retired_lock.read_bytes(),
    ) == lock_before
    assert (lock.parent / jobs.name).read_bytes() == b"replacement"
    assert not (lock.parent / lock.name).exists()


def test_reset_restores_replacement_when_it_changes_after_final_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    brain.write_bytes(b"admitted")
    replacement = tmp_path / "replacement.sqlite3"
    replacement.write_bytes(b"replacement")
    lock = tmp_path / "cache" / "forge-jobs-worker.lock"
    lock.write_bytes(b"worker-provenance")
    lock.chmod(0o600)
    lock_before = (lock.stat().st_ino, lock.stat().st_mode & 0o777, lock.read_bytes())
    original_rename = os.rename
    replaced = False

    def replace_before_quarantine(
        source: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        destination: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
    ) -> None:
        nonlocal replaced
        if not replaced and source == brain.name:
            replaced = True
            os.replace(replacement, brain)
        original_rename(source, destination, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)

    monkeypatch.setattr(os, "rename", replace_before_quarantine)

    with pytest.raises(RuntimeError, match="final deletion"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    assert brain.read_bytes() == b"replacement"
    assert (lock.stat().st_ino, lock.stat().st_mode & 0o777, lock.read_bytes()) == lock_before

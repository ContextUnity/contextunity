"""Real-process lock takeover regression for the local MCP Forge worker."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from support.worker_authority_harness import (
    mcp_owned_worker,
    read_embedding_observation,
    read_worker_readiness,
    wait_for_live_worker_lock,
    wait_for_released_worker_lock,
)


def test_mcp_worker_takeover_waits_for_killed_owner_and_preserves_denied_purge_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the successor of a killed owner reaches the `_doc` embedding loop."""
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.repository_purge_inventory import (
        workspace_purge_tombstone_name,
    )
    from contextunity.forge.workspace import worktree_service
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
    from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace

    cache_root = tmp_path / "cache"
    read_fd, write_fd = os.pipe()
    try:
        with mcp_owned_worker(
            cache_root, tmp_path / "owner-runtime", ignore_term=True
        ) as (
            workspace,
            owner,
            worker_contract,
            job_id,
            owner_embedding_started,
            owner_embedding_observation,
        ):
            lock = workspace.cache_dir / "forge-jobs-worker.lock"
            owner_lock = wait_for_live_worker_lock(
                lock, owner, embedding_hold=owner_embedding_started
            )
            assert owner_lock.owner is not None
            assert owner_lock.owner["contract"] == worker_contract
            assert owner_lock.owner["pid"] == owner.pid
            assert read_embedding_observation(owner_embedding_observation) == {
                "authorization_scheme": "Bearer",
                "capability": {"reason_code": "test_transport", "status": "unavailable"},
                "tenant_id": "_doc",
            }

            with mcp_owned_worker(
                cache_root, tmp_path / "successor-runtime", readiness_fd=write_fd
            ) as (
                successor_workspace,
                successor,
                successor_contract,
                successor_job_id,
                successor_embedding_started,
                successor_embedding_observation,
            ):
                os.close(write_fd)
                write_fd = -1
                assert successor_workspace == workspace
                assert successor_contract == worker_contract
                assert successor_job_id == job_id
                assert read_worker_readiness(read_fd) == {"schema": 1, "state": "standby"}
                assert not successor_embedding_started.exists()
                assert wait_for_live_worker_lock(lock, owner) == owner_lock

                jobs = workspace.cache_dir / "forge-jobs.sqlite3"
                tombstone = workspace.cache_dir / workspace_purge_tombstone_name(
                    workspace_id=workspace.workspace_id, instance_token="orphan-instance"
                )
                before = {
                    path: path.read_bytes() if path.exists() else None
                    for path in (
                        jobs,
                        lock,
                        tombstone,
                    )
                }
                record = DiscoveredWorkspace(
                    workspace_id=workspace.workspace_id,
                    root=tmp_path / "orphan-root",
                    common_dir=tmp_path,
                    instance_token="orphan-instance",
                    state="orphaned",
                    cache_dir=workspace.cache_dir,
                )

                def no_recovery(_cache_root: Path, _workspace_id: str) -> None:
                    return None

                monkeypatch.setattr(worktree_service, "_purge_effect_guard", lambda: None)
                monkeypatch.setattr(
                    worktree_service,
                    "discover_workspace_purge_finalization",
                    no_recovery,
                )
                monkeypatch.setattr(
                    worktree_service, "require_local_mcp_write_contract", lambda: None
                )
                monkeypatch.setattr(
                    worktree_service, "_discovered_worktrees", lambda: (record,)
                )
                with pytest.raises(LocalEvidenceUnavailableError, match="worker"):
                    worktree_service.worktree(action="purge", workspace_id=workspace.workspace_id)

                assert {
                    path: path.read_bytes() if path.exists() else None for path in before
                } == before
                assert ForgeJobRepository(jobs).status(
                    workspace_id=workspace.workspace_id, job_id=job_id
                )["state"] == "queued"
                assert not successor_embedding_started.exists()

                owner.terminate()
                with pytest.raises(subprocess.TimeoutExpired):
                    owner.wait(timeout=0.1)
                assert wait_for_live_worker_lock(lock, owner) == owner_lock
                assert wait_for_released_worker_lock(lock).state == "present_held"
                owner.kill()
                assert owner.wait(timeout=15) is not None

                successor_lock = wait_for_live_worker_lock(
                    lock, successor, embedding_hold=successor_embedding_started
                )
                assert successor_lock.owner is not None
                assert successor_lock.owner["contract"] == worker_contract
                assert successor_lock.owner["pid"] == successor.pid
                assert successor.pid != owner.pid
                assert successor_embedding_started.exists()
                assert read_embedding_observation(successor_embedding_observation) == {
                    "authorization_scheme": "Bearer",
                    "capability": {"reason_code": "test_transport", "status": "unavailable"},
                    "tenant_id": "_doc",
                }
                successor.terminate()
                assert successor.wait(timeout=15) is not None
                released = wait_for_released_worker_lock(lock)
                assert lock.exists()
                assert released.state == "present_released"
    finally:
        if write_fd >= 0:
            os.close(write_fd)
        os.close(read_fd)

"""Real-process lock takeover regression for the local MCP Forge worker."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.forge_mcp,
    pytest.mark.skipif(
        os.name != "posix",
        reason="worker takeover readiness inherits a POSIX file descriptor",
    ),
]


def test_mcp_worker_readiness_fd_requires_posix(monkeypatch: pytest.MonkeyPatch) -> None:
    """The inherited readiness descriptor is rejected before an unsupported spawn."""
    from services.forge.tests.support import worker_authority_harness

    monkeypatch.setattr(worker_authority_harness.os, "name", "nt")

    with pytest.raises(RuntimeError, match="require POSIX"):
        worker_authority_harness.worker_popen_kwargs(7)


def test_mcp_worker_successor_recovers_live_owner_job_before_lease_expiry(
    tmp_path: Path,
) -> None:
    """A standby successor recovers a killed owner's running job after lock takeover."""
    from contextunity.forge.jobs.repository import ForgeJobRepository

    from services.forge.tests.support.worker_authority_harness import (
        mcp_owned_worker,
        read_worker_readiness,
        wait_for_live_worker_lock,
    )

    cache_root = tmp_path / "cache"
    owner_read_fd, owner_write_fd = os.pipe()
    successor_read_fd, successor_write_fd = os.pipe()
    try:
        with mcp_owned_worker(
            cache_root,
            tmp_path / "owner-runtime",
            ignore_term=True,
            blocking_document_ingest=True,
            readiness_fd=owner_write_fd,
        ) as (
            workspace,
            owner,
            worker_contract,
            job_id,
            _owner_embedding_started,
            _owner_embedding_observation,
        ):
            os.close(owner_write_fd)
            owner_write_fd = -1
            lock = workspace.cache_dir / "forge-jobs-worker.lock"
            owner_document_ingest_started = tmp_path / "owner-runtime" / "document-ingest-started"
            owner_lock = wait_for_live_worker_lock(lock, owner, embedding_hold=owner_document_ingest_started)
            assert owner_lock.owner is not None
            assert owner_lock.owner["contract"] == worker_contract
            assert owner_lock.owner["pid"] == owner.pid
            assert read_worker_readiness(owner_read_fd) == {"schema": 1, "state": "active"}
            jobs = workspace.cache_dir / "forge-jobs.sqlite3"
            assert owner_document_ingest_started.exists()
            repository = ForgeJobRepository(jobs)
            running = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
            assert running["state"] == "running"
            recovery_subscription = repository.subscribe(
                workspace_id=workspace.workspace_id,
                job_id=job_id,
                consumer_key="authority-takeover",
            )

            with mcp_owned_worker(
                cache_root,
                tmp_path / "successor-runtime",
                readiness_fd=successor_write_fd,
            ) as (
                successor_workspace,
                successor,
                successor_contract,
                _successor_job_id,
                successor_embedding_started,
                _successor_embedding_observation,
            ):
                os.close(successor_write_fd)
                successor_write_fd = -1
                assert successor_workspace == workspace
                assert successor_contract == worker_contract
                assert read_worker_readiness(successor_read_fd) == {"schema": 1, "state": "standby"}
                assert wait_for_live_worker_lock(lock, owner) == owner_lock
                assert not successor_embedding_started.exists()
                assert repository.status(workspace_id=workspace.workspace_id, job_id=job_id) == running
                assert not any(
                    event["error_code"] == "worker_recovered"
                    for event in repository.read_events(
                        workspace_id=workspace.workspace_id,
                        subscription_id=recovery_subscription["subscription_id"],
                    )
                )

                assert time.time() < running["updated_at"] + 60
                owner.kill()
                assert owner.wait(timeout=15) is not None

                successor_lock = wait_for_live_worker_lock(lock, successor, embedding_hold=successor_embedding_started)
                assert successor_lock.owner is not None
                assert successor_lock.owner["contract"] == worker_contract
                assert successor_lock.owner["pid"] == successor.pid
                assert successor.pid != owner.pid
                recovered = [
                    event
                    for event in repository.read_events(
                        workspace_id=workspace.workspace_id,
                        subscription_id=recovery_subscription["subscription_id"],
                    )
                    if event["state"] == "queued" and event["error_code"] == "worker_recovered"
                ]
                assert len(recovered) == 1
                recovered_at = recovered[0]["timestamp"]
                assert isinstance(recovered_at, float)
                assert recovered_at < running["updated_at"] + 60
    finally:
        if owner_write_fd >= 0:
            os.close(owner_write_fd)
        os.close(owner_read_fd)
        if successor_write_fd >= 0:
            os.close(successor_write_fd)
        os.close(successor_read_fd)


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

    from services.forge.tests.support.worker_authority_harness import (
        mcp_owned_worker,
        read_embedding_observation,
        read_worker_readiness,
        wait_for_live_worker_lock,
        wait_for_released_worker_lock,
    )

    cache_root = tmp_path / "cache"
    owner_read_fd, owner_write_fd = os.pipe()
    successor_read_fd, successor_write_fd = os.pipe()
    try:
        with mcp_owned_worker(
            cache_root,
            tmp_path / "owner-runtime",
            ignore_term=True,
            readiness_fd=owner_write_fd,
        ) as (
            workspace,
            owner,
            worker_contract,
            job_id,
            owner_embedding_started,
            owner_embedding_observation,
        ):
            os.close(owner_write_fd)
            owner_write_fd = -1
            lock = workspace.cache_dir / "forge-jobs-worker.lock"
            owner_lock = wait_for_live_worker_lock(lock, owner, embedding_hold=owner_embedding_started)
            assert owner_lock.owner is not None
            assert owner_lock.owner["contract"] == worker_contract
            assert owner_lock.owner["pid"] == owner.pid
            assert read_worker_readiness(owner_read_fd) == {"schema": 1, "state": "active"}
            assert read_embedding_observation(owner_embedding_observation) == {
                "authorization_scheme": "Bearer",
                "capability": {"reason_code": "test_transport", "status": "unavailable"},
                "tenant_id": "_doc",
            }

            with mcp_owned_worker(
                cache_root,
                tmp_path / "successor-runtime",
                readiness_fd=successor_write_fd,
            ) as (
                successor_workspace,
                successor,
                successor_contract,
                successor_job_id,
                successor_embedding_started,
                successor_embedding_observation,
            ):
                os.close(successor_write_fd)
                successor_write_fd = -1
                assert successor_workspace == workspace
                assert successor_contract == worker_contract
                assert successor_job_id == job_id
                assert read_worker_readiness(successor_read_fd) == {
                    "schema": 1,
                    "state": "standby",
                }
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
                monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", lambda: None)
                monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: (record,))
                with pytest.raises(LocalEvidenceUnavailableError, match="worker"):
                    worktree_service.worktree(action="purge", workspace_id=workspace.workspace_id)

                assert {path: path.read_bytes() if path.exists() else None for path in before} == before
                assert (
                    ForgeJobRepository(jobs).status(workspace_id=workspace.workspace_id, job_id=job_id)["state"]
                    == "queued"
                )
                assert not successor_embedding_started.exists()

                owner.terminate()
                with pytest.raises(subprocess.TimeoutExpired):
                    owner.wait(timeout=0.1)
                assert wait_for_live_worker_lock(lock, owner) == owner_lock
                assert wait_for_released_worker_lock(lock).state == "present_held"
                owner.kill()
                assert owner.wait(timeout=15) is not None

                successor_lock = wait_for_live_worker_lock(lock, successor, embedding_hold=successor_embedding_started)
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
        if owner_write_fd >= 0:
            os.close(owner_write_fd)
        os.close(owner_read_fd)
        if successor_write_fd >= 0:
            os.close(successor_write_fd)
        os.close(successor_read_fd)

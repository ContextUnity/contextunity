# pyright: reportPrivateUsage=false
"""Repository-authority regressions for checkpoint job admission."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.forge.jobs.contracts import JobStatus, SubscriptionResult
from contextunity.forge.workspace import checkpoint_admission, checkpoint_job_admission
from contextunity.forge.workspace.identity import LocalWorkspace


class _Repository:
    def status(self, *, workspace_id: str, job_id: str) -> JobStatus:
        return {
            "job_id": job_id,
            "workspace_id": workspace_id,
            "kind": "docs.refresh.v1",
            "state": "queued",
            "resource_key_hash": "resource",
            "revision": "revision",
            "sequence": 1,
            "attempt": 0,
            "result_code": None,
            "error_code": None,
            "items_total": 0,
            "items_completed": 0,
            "items_failed": 0,
            "created_at": 0.0,
            "updated_at": 0.0,
            "successor_job_id": None,
            "successor_state": None,
        }

    def subscribe(
        self,
        *,
        workspace_id: str,
        job_id: str,
        consumer_key: str,
        ttl_seconds: float,
    ) -> SubscriptionResult:
        assert workspace_id == "workspace"
        assert job_id == "11111111-1111-4111-8111-111111111111"
        assert consumer_key == "checkpoint"
        assert ttl_seconds == 300.0
        return {
            "subscription_id": "22222222-2222-4222-8222-222222222222",
            "job_id": job_id,
            "cursor": 0,
            "expires_at": 300.0,
        }


def test_checkpoint_admission_keeps_repository_factory_call_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=tmp_path,
        workspace_id="workspace",
        instance_token="fixture",
    )
    original_factory = checkpoint_job_admission.open_job_repository
    repository = _Repository()

    def open_repository(_workspace: LocalWorkspace) -> _Repository:
        return repository

    monkeypatch.setattr(checkpoint_admission, "open_job_repository", open_repository)

    admitted = checkpoint_admission._admit_checkpoint_job(
        workspace,
        job_id="11111111-1111-4111-8111-111111111111",
        kind="docs.refresh.v1",
        consumer_key="checkpoint",
        sequence=1,
        revision="revision",
    )

    assert admitted.subscription_id == "22222222-2222-4222-8222-222222222222"
    assert checkpoint_job_admission.open_job_repository is original_factory

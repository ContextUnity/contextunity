"""Admission ordering tests for Forge durable jobs."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.forge_job_setup import enqueue

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, DOCS_REFRESH_KIND
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository


def test_repository_preserves_global_admission_order_when_wall_clock_moves_backward(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:first-request",
        revision="revision-1",
        payload={},
    )
    now[0] = 99.0
    second = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:second-request",
        revision="revision-2",
        payload={},
    )

    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")

    assert claim is not None
    assert claim["job_id"] == first["job_id"]
    assert claim["job_id"] != second["job_id"]
    assert first["sequence"] == second["sequence"] == 1


def test_enqueue_deduplicates_exact_revision_and_supersedes_queued_successor(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")

    first = enqueue(repository, "revision-1")
    duplicate = enqueue(repository, "revision-1")
    second = enqueue(repository, "revision-2")

    assert duplicate == first
    assert repository.status(workspace_id="workspace-1", job_id=first)["state"] == "superseded"
    assert repository.status(workspace_id="workspace-1", job_id=second)["state"] == "queued"


def test_ordered_documentation_revisions_do_not_supersede_each_other(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:request",
        revision="revision-1",
        payload={},
    )
    second = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:request",
        revision="revision-2",
        payload={},
    )

    assert (
        repository.status(workspace_id="workspace-1", job_id=first["job_id"])["state"] == "queued"
    )
    assert (
        repository.status(workspace_id="workspace-1", job_id=second["job_id"])["state"] == "queued"
    )


def test_exact_dedupe_extends_quiet_deadline_without_exceeding_max_delay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    policy = EnqueuePolicy(quiet_delay_seconds=5.0, max_delay_seconds=12.0)

    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="exact-revision",
        payload={},
        policy=policy,
    )
    now[0] = 104.0
    second = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="exact-revision",
        payload={},
        policy=policy,
    )
    assert second["job_id"] == first["job_id"]
    assert second["deduplicated"] is True
    assert repository.next_readiness_deadline(workspace_id="workspace-1") == 109.0
    now[0] = 108.0
    third = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="exact-revision",
        payload={},
        policy=policy,
    )
    assert third["job_id"] == first["job_id"]
    assert repository.next_readiness_deadline(workspace_id="workspace-1") == 112.0
    assert repository.claim(workspace_id="workspace-1", owner="early") is None
    now[0] = 112.0
    claim = repository.claim(workspace_id="workspace-1", owner="ready")
    assert claim is not None and claim["job_id"] == first["job_id"]


def test_bypass_policy_is_immediately_ready_and_clock_jumps_fail_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    delayed = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="delayed",
        revision="revision-1",
        payload={},
        policy=EnqueuePolicy(quiet_delay_seconds=5.0, max_delay_seconds=10.0),
    )
    now[0] = 90.0
    backward = repository.claim(workspace_id="workspace-1", owner="clock-jump")
    assert backward is not None and backward["job_id"] == delayed["job_id"]

    bypassed = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="forced",
        revision="revision-2",
        payload={"force": True},
        policy=EnqueuePolicy(
            quiet_delay_seconds=5.0,
            max_delay_seconds=10.0,
            bypass_debounce=True,
        ),
    )
    immediate = repository.claim(workspace_id="workspace-1", owner="forced")
    assert immediate is not None and immediate["job_id"] == bypassed["job_id"]

"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from support.forge_job_setup import enqueue, sqlite_connection

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    DOCS_REFRESH_KIND,
)
from contextunity.forge.jobs.errors import (
    ForgeJobConflictError,
    ForgeJobInvalidArgumentError,
    ForgeJobNotFoundError,
)
from contextunity.forge.jobs.repository import ForgeJobRepository


def test_expired_lease_is_recovered_and_old_epoch_is_fenced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    enqueue(repository, "revision-1")
    stale = repository.claim(
        workspace_id="workspace-1",
        owner="worker-1",
        lease_seconds=1.0,
    )
    assert stale is not None

    now[0] = 102.0
    with pytest.raises(ForgeJobConflictError):
        repository.complete(stale, result_code="rebuilt")
    with pytest.raises(ForgeJobConflictError):
        repository.renew(stale, lease_seconds=1.0)
    with pytest.raises(ForgeJobConflictError):
        repository.update_progress(
            stale,
            items_total=0,
            items_completed=0,
            items_failed=0,
        )
    replacement = repository.claim(
        workspace_id="workspace-1",
        owner="worker-2",
        lease_seconds=1.0,
    )
    assert replacement is not None
    assert replacement["lease_epoch"] == stale["lease_epoch"] + 1
    with pytest.raises(ForgeJobConflictError):
        repository.complete(stale, result_code="rebuilt")
    repository.complete(replacement, result_code="rebuilt")


def test_subscription_replays_redacted_ordered_events_and_acknowledges(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="session:test",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None

    repository.complete(claim, result_code="rebuilt")

    events = repository.read_events(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
    )
    assert [event["state"] for event in events] == ["queued", "running", "succeeded"]
    assert all("resource_key" not in event for event in events)

    cursor = events[-1]["event_seq"]
    repository.acknowledge(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
        cursor=cursor,
    )
    assert (
        repository.read_events(
            workspace_id="workspace-1",
            subscription_id=subscription["subscription_id"],
        )
        == []
    )


def test_subscription_rejects_negative_regressing_and_overshoot_acknowledgements(
    tmp_path: Path,
) -> None:
    """A durable subscription cursor advances monotonically within its event range."""
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="cursor-fault-reader",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")
    subscription_id = subscription["subscription_id"]

    with pytest.raises(ForgeJobInvalidArgumentError, match="Invalid event cursor"):
        repository.acknowledge(
            workspace_id="workspace-1",
            subscription_id=subscription_id,
            cursor=-1,
        )
    assert (
        repository.subscription_cursor(workspace_id="workspace-1", subscription_id=subscription_id)
        == 0
    )

    repository.acknowledge(
        workspace_id="workspace-1",
        subscription_id=subscription_id,
        cursor=2,
    )
    assert (
        repository.subscription_cursor(workspace_id="workspace-1", subscription_id=subscription_id)
        == 2
    )
    for invalid_cursor in (1, 4):
        with pytest.raises(ForgeJobConflictError, match="cursor transition"):
            repository.acknowledge(
                workspace_id="workspace-1",
                subscription_id=subscription_id,
                cursor=invalid_cursor,
            )
        assert (
            repository.subscription_cursor(
                workspace_id="workspace-1", subscription_id=subscription_id
            )
            == 2
        )


def test_claim_job_never_claims_an_older_queued_workspace_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_admission

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    admitted = repository.admit_workspace_purge(
        workspace_id="workspace-1",
        instance_token="instance-1",
        revision="orphan-identity",
    )

    def no_purge_fence(_: sqlite3.Connection, __: str) -> bool:
        return False

    with monkeypatch.context() as patched:
        patched.setattr(repository_admission, "workspace_purge_fence", no_purge_fence)
        older = repository.enqueue(
            workspace_id="workspace-1",
            kind=DOCS_REFRESH_KIND,
            resource_key="older",
            revision="older",
            payload={},
        )

    assert (
        repository.claim_job(job_id=older["job_id"], workspace_id="workspace-1", owner="ordinary")
        is None
    )

    claim = repository.claim_job(
        job_id=admitted["job_id"], workspace_id="workspace-1", owner="purge"
    )

    assert claim is not None
    assert claim["job_id"] == admitted["job_id"]
    assert (
        repository.status(workspace_id="workspace-1", job_id=older["job_id"])["state"] == "queued"
    )


def test_claim_quarantines_malformed_payload_and_continues(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    poison = enqueue(repository, "revision-1")
    valid = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-2",
        revision="revision-2",
        payload={},
    )["job_id"]
    with sqlite_connection(repository.database) as connection:
        connection.execute(
            "UPDATE forge_jobs SET payload_json='not-json' WHERE job_id=?",
            (poison,),
        )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == valid
    poison_status = repository.status(workspace_id="workspace-1", job_id=poison)
    assert poison_status["state"] == "failed"
    assert poison_status["error_code"] == "malformed_payload"


def test_renewed_lease_prevents_takeover(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.forge.jobs import repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=2.0)
    assert claim is not None
    now[0] = 101.0
    repository.renew(claim, lease_seconds=2.0)
    now[0] = 102.5
    assert repository.claim(workspace_id="workspace-1", owner="worker-2") is None
    repository.complete(claim, result_code="rebuilt")


def test_terminal_retention_preserves_unexpired_subscription(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage

    monkeypatch.setattr(repository_storage, "MAX_TERMINAL_JOBS", 0)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="reader",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")
    assert repository.status(workspace_id="workspace-1", job_id=job_id)["state"] == "succeeded"
    assert repository.read_events(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
    )


def test_expired_subscription_allows_terminal_job_and_event_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage, repository_subscriptions

    now = [100.0]
    monkeypatch.setattr(repository_storage, "MAX_TERMINAL_JOBS", 0)
    monkeypatch.setattr(repository_subscriptions.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="expiring-reader",
        ttl_seconds=1.0,
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")

    now[0] = 102.0
    enqueue(repository, "revision-2")

    with pytest.raises(ForgeJobNotFoundError):
        repository.read_events(
            workspace_id="workspace-1",
            subscription_id=subscription["subscription_id"],
        )
    with sqlite_connection(repository.database) as connection:
        assert connection.execute(
            "SELECT count(*) FROM forge_job_subscriptions WHERE subscription_id=?",
            (subscription["subscription_id"],),
        ).fetchone() == (0,)
    with pytest.raises(ForgeJobNotFoundError):
        repository.status(workspace_id="workspace-1", job_id=job_id)
    with sqlite_connection(repository.database) as connection:
        assert connection.execute(
            "SELECT count(*) FROM forge_job_events WHERE job_id=?", (job_id,)
        ).fetchone() == (0,)


def test_event_hard_cap_explicitly_expires_lagging_subscription(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage
    from contextunity.forge.jobs.errors import ForgeJobNotFoundError

    monkeypatch.setattr(repository_storage, "MAX_EVENTS", 2)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="lagging-reader",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")

    with pytest.raises(ForgeJobNotFoundError):
        repository.read_events(
            workspace_id="workspace-1",
            subscription_id=subscription["subscription_id"],
        )

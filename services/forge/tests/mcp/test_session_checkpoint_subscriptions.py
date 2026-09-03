"""Regression coverage for checkpoint-owned durable job subscriptions."""

from __future__ import annotations

import threading
from pathlib import Path

from support.workspace_mcp_fixtures import workspace_config

from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.workspace import service as tools
from contextunity.forge.workspace.contracts import SessionCheckpointReceipt
from contextunity.forge.workspace.runtime import workspace_for_config

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_concurrent_identical_checkpoints_reuse_jobs_with_independent_subscriptions(
    workspace: Path,
) -> None:
    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    local_workspace = workspace_for_config(workspace_config(workspace))
    start = threading.Barrier(3)
    receipts: list[SessionCheckpointReceipt] = []
    errors: list[Exception] = []
    result_lock = threading.Lock()

    def checkpoint() -> None:
        try:
            start.wait()
            receipt = tools.session_checkpoint()
            with result_lock:
                receipts.append(receipt)
        except Exception as error:
            with result_lock:
                errors.append(error)

    callers = [threading.Thread(target=checkpoint) for _ in range(2)]
    for caller in callers:
        caller.start()
    start.wait()
    for caller in callers:
        caller.join()

    assert errors == []
    assert len(receipts) == 2
    first, second = receipts
    assert first.changed_set_fingerprint == second.changed_set_fingerprint
    assert {first.reused, second.reused} == {False, True}
    assert first.documentation.job_ids == second.documentation.job_ids
    job_id = first.documentation.job_ids[0]
    first_subscription_id = first.documentation.subscription_ids[0]
    second_subscription_id = second.documentation.subscription_ids[0]
    assert first_subscription_id != second_subscription_id

    repository = open_job_repository(local_workspace)
    assert (
        repository.subscription_cursor(
            workspace_id=local_workspace.workspace_id,
            subscription_id=first_subscription_id,
        )
        == 0
    )
    assert (
        repository.subscription_cursor(
            workspace_id=local_workspace.workspace_id,
            subscription_id=second_subscription_id,
        )
        == 0
    )
    claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-test")
    assert claim is not None
    assert claim["job_id"] == job_id
    repository.complete(claim, result_code="documentation_updated")

    first_events = repository.read_events(
        workspace_id=local_workspace.workspace_id,
        subscription_id=first_subscription_id,
    )
    second_events = repository.read_events(
        workspace_id=local_workspace.workspace_id,
        subscription_id=second_subscription_id,
    )
    assert first_events == second_events
    repository.acknowledge(
        workspace_id=local_workspace.workspace_id,
        subscription_id=first_subscription_id,
        cursor=first_events[-1]["event_seq"],
    )
    assert (
        repository.read_events(
            workspace_id=local_workspace.workspace_id,
            subscription_id=first_subscription_id,
        )
        == []
    )
    assert (
        repository.read_events(
            workspace_id=local_workspace.workspace_id,
            subscription_id=second_subscription_id,
        )
        == second_events
    )

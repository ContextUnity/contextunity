"""Checkpoint admission contract mutation matrices."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest
from support.workspace_mcp_fixtures import (
    assert_accepted_documentation_receipt,
    run_git,
    workspace_config,
)

from contextunity.forge.jobs.contracts import EnqueueResult, JobState, JobStatus, SubscriptionResult
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.workspace import checkpoint_admission
from contextunity.forge.workspace.contracts import CheckpointCodeMap, CheckpointJob
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.identity import LocalWorkspace

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.parametrize(
    ("queue_outcome", "blocker_code"),
    [
        (LocalEvidenceInvariantError("queue unavailable"), "FORGE_LOCAL_EVIDENCE_INVARIANT"),
        (LocalEvidenceUnavailableError("queue unavailable"), "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"),
        ({}, "FORGE_LOCAL_EVIDENCE_INVARIANT"),
        ({"job_id": "job-1", "status": "rejected"}, "FORGE_LOCAL_EVIDENCE_INVARIANT"),
    ],
    ids=["invariant-error", "unavailable-error", "malformed-receipt", "rejected-status"],
)
def test_session_checkpoint_blocks_doc_queue_rejection_without_false_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    queue_outcome: Exception | object,
    blocker_code: str,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    def reject_documentation_queue(
        *,
        service: str | None = None,
        force: bool = False,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        workspace: LocalWorkspace | None = None,
    ) -> object:
        del service, force, paths, deleted_source_paths, workspace
        if isinstance(queue_outcome, Exception):
            raise queue_outcome
        return queue_outcome

    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", reject_documentation_queue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert any(blocker_code in blocker for blocker in receipt.blockers)


@pytest.mark.parametrize(
    ("code_map_error", "blocker_code"),
    [
        (OSError("index unavailable"), "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"),
        (LocalEvidenceInvariantError("corpus_hash"), "FORGE_LOCAL_EVIDENCE_INVARIANT"),
    ],
    ids=["os-error", "invariant-error"],
)
def test_session_checkpoint_returns_partial_receipt_after_code_map_failure(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    code_map_error: Exception,
    blocker_code: str,
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    def reject_refresh(
        _workspace: LocalWorkspace,
        *,
        force: bool = False,
        bypass_debounce: bool = False,
    ) -> EnqueueResult:
        del force, bypass_debounce
        raise code_map_error

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=reject_refresh,
        )

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", queue_checkpoint_code_map)
    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "blocked"
    assert receipt.documentation.status == "queued"
    assert any(blocker_code in blocker for blocker in receipt.blockers)
    assert_accepted_documentation_receipt(tools, receipt)


@pytest.mark.parametrize(
    ("extension", "action"),
    [
        (".md", "changed"),
        (".py", "changed"),
        (".proto", "changed"),
        (".yaml", "changed"),
        (".yml", "changed"),
        (".md", "deleted"),
        (".md", "renamed"),
    ],
)
def test_session_checkpoint_admits_document_source_extensions_with_action_coverage(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    extension: str,
    action: str,
) -> None:
    from contextunity.forge.workspace import service as tools

    path = f"docs/architecture/current{extension}"
    original_path = f"docs/architecture/original{extension}"
    current = workspace / path
    original = workspace / original_path
    current.parent.mkdir(parents=True)
    if action == "deleted":
        original.write_text("content\n", encoding="utf-8")
        run_git(workspace, "add", original_path)
        run_git(workspace, "commit", "-m", "document")
        original.unlink()
    elif action == "renamed":
        original.write_text("content\n", encoding="utf-8")
        run_git(workspace, "add", original_path)
        run_git(workspace, "commit", "-m", "document")
        run_git(workspace, "mv", original_path, path)
    else:
        current.write_text("content\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    receipt = tools.session_checkpoint()

    expected_path = f"{workspace.name}/{path}"
    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == ([] if action == "deleted" else [expected_path])
    assert receipt.documentation.deleted_source_paths == (
        [original_path] if action in {"deleted", "renamed"} else []
    )


def test_session_checkpoint_ignores_unsupported_document_source_extension(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    unsupported = workspace / "docs" / "architecture" / "ignored.txt"
    unsupported.parent.mkdir(parents=True)
    unsupported.write_text("content\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "skipped"
    assert receipt.documentation.paths == []
    assert receipt.documentation.deleted_source_paths == []


def test_session_checkpoint_blocks_inconsistent_code_map_durable_receipt(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import refresh_job

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    enqueue = refresh_job.enqueue_code_map_refresh

    def enqueue_with_bad_sequence(
        local: LocalWorkspace, *, force: bool = False, bypass_debounce: bool = False
    ) -> EnqueueResult:
        queued = enqueue(local, force=force, bypass_debounce=bypass_debounce)
        queued["sequence"] += 1
        return queued

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=enqueue_with_bad_sequence,
        )

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", queue_checkpoint_code_map)
    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == "blocked"
    assert receipt.jobs == []
    assert receipt.blockers == ["Code Map refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"]


@pytest.mark.parametrize("field", ["workspace_id", "kind", "sequence", "revision", "subscription"])
def test_session_checkpoint_blocks_inconsistent_documentation_durable_records(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    if field == "subscription":
        subscribe = ForgeJobRepository.subscribe

        def inconsistent_subscription(
            self: ForgeJobRepository,
            *,
            workspace_id: str,
            job_id: str,
            consumer_key: str,
            ttl_seconds: float = 300.0,
        ) -> SubscriptionResult:
            subscription = subscribe(
                self,
                workspace_id=workspace_id,
                job_id=job_id,
                consumer_key=consumer_key,
                ttl_seconds=ttl_seconds,
            )
            subscription["job_id"] = "other-job"
            return subscription

        monkeypatch.setattr(ForgeJobRepository, "subscribe", inconsistent_subscription)
    else:
        status = ForgeJobRepository.status

        def inconsistent_status(
            self: ForgeJobRepository, *, workspace_id: str, job_id: str
        ) -> JobStatus:
            durable = status(self, workspace_id=workspace_id, job_id=job_id)
            if field == "workspace_id":
                durable["workspace_id"] = "other-workspace"
            elif field == "kind":
                durable["kind"] = "workspace.code_map.refresh.v1"
            elif field == "sequence":
                durable["sequence"] = 0
            else:
                durable["revision"] = ""
            return durable

        monkeypatch.setattr(ForgeJobRepository, "status", inconsistent_status)

    receipt = tools.session_checkpoint(refresh_code_map="skip")

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert receipt.jobs == []
    assert receipt.blockers == [
        "Documentation queue refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"
    ]


def test_session_checkpoint_does_not_swallow_code_map_programming_error(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    def programming_error(*_args: object, **_kwargs: object) -> object:
        raise KeyError("unexpected internal seam")

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", programming_error)

    with pytest.raises(KeyError, match="unexpected internal seam"):
        tools.session_checkpoint(refresh_docs="skip")


@pytest.mark.parametrize(
    ("durable_state", "code_map_status", "terminal_state"),
    [
        ("queued", "queued", "pending"),
        ("running", "queued", "pending"),
        ("succeeded", "queued", "succeeded"),
        ("failed", "queued", "failed"),
        ("superseded", "blocked", "blocked"),
    ],
)
def test_session_checkpoint_projects_code_map_enqueue_status_race(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    durable_state: Literal["queued", "running", "succeeded", "failed", "superseded"],
    code_map_status: Literal["queued", "blocked"],
    terminal_state: Literal["pending", "succeeded", "failed", "blocked"],
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import refresh_job

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    enqueue = refresh_job.enqueue_code_map_refresh
    subscribe = ForgeJobRepository.subscribe
    status = ForgeJobRepository.status
    status_reads: list[JobState] = []

    def enqueue_without_transition(
        local: LocalWorkspace, *, force: bool = False, bypass_debounce: bool = False
    ) -> EnqueueResult:
        del bypass_debounce
        return enqueue(local, force=force, bypass_debounce=True)

    def transition_after_subscription() -> None:
        if durable_state == "queued":
            return
        claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-race")
        assert claim is not None
        if durable_state == "succeeded":
            repository.complete(claim, result_code="rebuilt")
        elif durable_state == "failed":
            repository.fail(claim, error_code="checkpoint-race", retryable=False)
        elif durable_state == "superseded":
            repository.supersede(claim)

    def record_status(self: ForgeJobRepository, *, workspace_id: str, job_id: str) -> JobStatus:
        durable = status(self, workspace_id=workspace_id, job_id=job_id)
        status_reads.append(durable["state"])
        return durable

    def subscribe_then_transition(
        self: ForgeJobRepository,
        *,
        workspace_id: str,
        job_id: str,
        consumer_key: str,
        ttl_seconds: float = 300.0,
    ) -> SubscriptionResult:
        assert status_reads == ["queued"]
        subscription = subscribe(
            self,
            workspace_id=workspace_id,
            job_id=job_id,
            consumer_key=consumer_key,
            ttl_seconds=ttl_seconds,
        )
        transition_after_subscription()
        return subscription

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=enqueue_without_transition,
        )

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", queue_checkpoint_code_map)
    monkeypatch.setattr(ForgeJobRepository, "status", record_status)
    monkeypatch.setattr(ForgeJobRepository, "subscribe", subscribe_then_transition)
    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == code_map_status
    assert receipt.terminal_state == terminal_state
    assert status_reads == ["queued", durable_state]
    if durable_state == "superseded":
        assert receipt.jobs == []
        assert receipt.blockers == ["Code Map refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"]
    else:
        assert receipt.jobs[0].state == durable_state
        assert receipt.blockers == []


@pytest.mark.parametrize(
    ("durable_state", "documentation_status", "terminal_state"),
    [
        ("queued", "queued", "pending"),
        ("running", "queued", "pending"),
        ("succeeded", "queued", "succeeded"),
        ("failed", "queued", "failed"),
        ("superseded", "blocked", "blocked"),
    ],
)
def test_session_checkpoint_projects_documentation_enqueue_status_race(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    durable_state: Literal["queued", "running", "succeeded", "failed", "superseded"],
    documentation_status: Literal["queued", "blocked"],
    terminal_state: Literal["pending", "succeeded", "failed", "blocked"],
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    status = ForgeJobRepository.status
    subscribe = ForgeJobRepository.subscribe
    status_reads: list[JobState] = []
    subscription_ids: list[str] = []
    subscription_job_ids: list[str] = []

    def transition_after_subscription() -> None:
        if durable_state == "queued":
            return
        claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-race")
        assert claim is not None
        if durable_state == "succeeded":
            repository.complete(claim, result_code="documentation_updated")
        elif durable_state == "failed":
            repository.fail(claim, error_code="checkpoint-race", retryable=False)
        elif durable_state == "superseded":
            repository.supersede(claim)

    def record_status(self: ForgeJobRepository, *, workspace_id: str, job_id: str) -> JobStatus:
        durable = status(self, workspace_id=workspace_id, job_id=job_id)
        status_reads.append(durable["state"])
        return durable

    def subscribe_then_transition(
        self: ForgeJobRepository,
        *,
        workspace_id: str,
        job_id: str,
        consumer_key: str,
        ttl_seconds: float = 300.0,
    ) -> SubscriptionResult:
        assert status_reads == ["queued"]
        subscription = subscribe(
            self,
            workspace_id=workspace_id,
            job_id=job_id,
            consumer_key=consumer_key,
            ttl_seconds=ttl_seconds,
        )
        subscription_ids.append(subscription["subscription_id"])
        subscription_job_ids.append(subscription["job_id"])
        transition_after_subscription()
        return subscription

    monkeypatch.setattr(ForgeJobRepository, "status", record_status)
    monkeypatch.setattr(ForgeJobRepository, "subscribe", subscribe_then_transition)
    receipt = tools.session_checkpoint(refresh_code_map="skip")

    assert receipt.documentation.status == documentation_status
    assert receipt.terminal_state == terminal_state
    assert status_reads == ["queued", durable_state]
    if durable_state == "superseded":
        assert receipt.documentation.job_ids == []
        assert receipt.documentation.subscription_ids == []
        assert receipt.jobs == []
        assert receipt.blockers == [
            "Documentation queue refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"
        ]
        assert len(subscription_ids) == 1
        assert len(subscription_job_ids) == 1
        assert (
            repository.subscription_cursor(
                workspace_id=local_workspace.workspace_id,
                subscription_id=subscription_ids[0],
            )
            == 0
        )
        durable = status(
            repository,
            workspace_id=local_workspace.workspace_id,
            job_id=subscription_job_ids[0],
        )
        assert durable["state"] == "superseded"
    else:
        assert receipt.documentation.subscription_ids == subscription_ids
        assert receipt.jobs[0].state == durable_state
        assert receipt.blockers == []

"""Generic Forge lifecycle tests for documentation maintenance jobs."""

import asyncio
import json
import sqlite3
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from uuid import UUID, uuid4

import pytest

from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.jobs import workspace_purge, workspace_purge_execution
from contextunity.forge.jobs.contracts import (
    DOCS_RENAME_KIND,
    ClaimedJob,
    DocumentLifecycleReceipt,
    DocumentLifecycleReceiptInput,
    WorkspacePurgePlanItem,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(tmp_path: Path) -> LocalWorkspace:
    cache = tmp_path / "workspace-1"
    cache.mkdir()
    cache.chmod(0o700)
    marker = cache / ".workspace-instance"
    marker.write_text("fixture-instance", encoding="utf-8")
    marker.chmod(0o600)
    return LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-1",
        instance_token="fixture-instance",
    )


def _admitted_purge_target(workspace: LocalWorkspace) -> workspace_purge.AdmittedOrphanWorkspace:
    common = workspace.root.stat()
    return {
        "workspace_id": workspace.workspace_id,
        "root": str(workspace.root / "removed-worktree"),
        "common_dir": str(workspace.root),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(workspace.cache_dir),
        "instance_token": workspace.instance_token,
    }


def test_document_lifecycle_operation_id_is_exact_uuid5_over_the_fenced_tuple() -> None:
    operation_id = documentation_jobs.document_lifecycle_operation_id(
        workspace_id="workspace-1",
        job_id="11111111-1111-4111-8111-111111111111",
        document_key="forge:workspace-1:docs/proof.md",
        operation="create",
        input_revision="a" * 64,
    )

    assert operation_id == UUID("1a7605fc-43a8-59c3-90ed-4a86cd413d1b")


def test_exact_current_job_receipt_converges_after_post_receipt_crash() -> None:
    claim: ClaimedJob = {
        "job_id": "11111111-1111-4111-8111-111111111111",
        "workspace_id": "workspace-1",
        "kind": "docs.refresh.v1",
        "resource_key": "docs:refresh",
        "revision": "request-revision",
        "sequence": 1,
        "payload": {},
        "attempt": 2,
        "max_attempts": 3,
        "plan_digest": "plan",
        "items_total": 1,
        "items_completed": 0,
        "items_failed": 0,
        "lease_epoch": 2,
        "lease_owner": "worker-2",
    }
    document_key = "forge:workspace-1:docs/proof.md"
    input_revision = "a" * 64
    operation_id = documentation_jobs.document_lifecycle_operation_id(
        workspace_id=claim["workspace_id"],
        job_id=claim["job_id"],
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )
    receipt: DocumentLifecycleReceipt = {
        "operation_id": str(operation_id),
        "workspace_id": claim["workspace_id"],
        "job_id": claim["job_id"],
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": "22222222-2222-4222-8222-222222222222",
        "source_id": "33333333-3333-4333-8333-333333333333",
        "revision_id": "44444444-4444-4444-8444-444444444444",
        "previous_revision_id": "22222222-2222-4222-8222-222222222222",
        "operation": "replace",
        "outcome": "replaced",
        "state": "active",
        "receipt_sequence": 2,
        "accepted_at": 1.0,
    }

    assert documentation_jobs._receipt_completes_operation(
        receipt,
        claim=claim,
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )
    receipt["job_id"] = "55555555-5555-4555-8555-555555555555"
    assert not documentation_jobs._receipt_completes_operation(
        receipt,
        claim=claim,
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )


def test_delete_retry_after_receipt_append_does_not_call_brain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/old.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = "forge:workspace-1:docs/old.md"
    input_revision = "a" * 64
    operation_id = documentation_jobs.document_lifecycle_operation_id(
        workspace_id=workspace.workspace_id,
        job_id=queued["job_id"],
        document_key=document_key,
        operation="delete",
        input_revision=input_revision,
    )
    receipt: DocumentLifecycleReceiptInput = {
        "operation_id": str(operation_id),
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": "22222222-2222-4222-8222-222222222222",
        "source_id": "33333333-3333-4333-8333-333333333333",
        "revision_id": "44444444-4444-4444-8444-444444444444",
        "previous_revision_id": "22222222-2222-4222-8222-222222222222",
        "operation": "delete",
        "outcome": "deleted",
        "state": "deleted",
    }
    repository.record_document_lifecycle_receipt(claim, receipt=receipt)
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "open_brain_for_refresh",
        lambda: pytest.fail("completed delete must not call Brain"),
    )

    asyncio.run(
        documentation_jobs._delete_source(
            "docs/old.md",
            workspace,
            claim=claim,
            repository=repository,
        )
    )


def test_forced_replace_retry_after_receipt_append_does_not_call_brain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_text("# Guide\n", encoding="utf-8")
    input_revision = documentation_jobs._source_revision(
        workspace,
        "docs/guide.md",
        max_file_bytes=1024,
    )
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload={"service": None, "force": True, "paths": [], "deleted_source_paths": []},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = "forge:workspace-1:docs/guide.md"
    operation_id = documentation_jobs.document_lifecycle_operation_id(
        workspace_id=workspace.workspace_id,
        job_id=queued["job_id"],
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )
    receipt: DocumentLifecycleReceiptInput = {
        "operation_id": str(operation_id),
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": "22222222-2222-4222-8222-222222222222",
        "source_id": "33333333-3333-4333-8333-333333333333",
        "revision_id": "44444444-4444-4444-8444-444444444444",
        "previous_revision_id": "22222222-2222-4222-8222-222222222222",
        "operation": "replace",
        "outcome": "replaced",
        "state": "active",
    }
    repository.record_document_lifecycle_receipt(claim, receipt=receipt)
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type("Config", (), {"librarian_max_file_bytes": 1024})(),
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "open_brain_for_refresh",
        lambda: pytest.fail("completed replacement must not call Brain"),
    )
    operation: documentation_jobs._Operation = {
        "operation": "upsert",
        "source_path": "docs/guide.md",
        "path": str(source),
        "service": "contextunity",
        "source_group": "contextunity.docs",
        "revision": input_revision,
        "force": True,
    }

    asyncio.run(
        documentation_jobs._upsert(
            operation,
            workspace,
            claim=claim,
            repository=repository,
        )
    )


def test_workspace_purge_revalidates_target_deletes_exact_receipts_then_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    source_id = uuid4()
    revision_id = uuid4()
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:purge-seed",
        revision="seed",
        payload={},
    )
    seed_claim = repository.claim(workspace_id=workspace.workspace_id, owner="seed")
    assert seed_claim is not None
    repository.record_document_lifecycle_receipt(
        seed_claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": f"forge:{workspace.workspace_id}:docs/orphan.md",
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(source_id),
            "revision_id": str(revision_id),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    repository.complete(seed_claim, result_code="seeded")
    queued = repository.admit_workspace_purge(
        workspace_id=workspace.workspace_id,
        instance_token=workspace.instance_token,
        revision="orphan-identity",
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    commands: list[object] = []

    class Brain:
        async def delete_document(self, *, command: object) -> object:
            commands.append(command)
            return SimpleNamespace(
                outcome="deleted",
                state="deleted",
                source_id=source_id,
                revision_id=uuid4(),
                previous_revision_id=revision_id,
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[object]:
        yield Brain()

    sequence: list[str] = []

    def revalidate(target: workspace_purge.AdmittedOrphanWorkspace) -> None:
        assert target["workspace_id"] == workspace.workspace_id
        sequence.append("revalidated")

    monkeypatch.setattr(workspace_purge_execution.ingestion, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(workspace_purge_execution.ingestion, "documentation_tenant", lambda: "_doc")
    asyncio.run(
        workspace_purge.execute_workspace_purge(
            claim,
            repository=repository,
            target=_admitted_purge_target(workspace),
            revalidate_orphan=revalidate,
        )
    )

    command = commands[0]
    assert getattr(command, "source").source_path == "docs/orphan.md"
    assert getattr(command, "scope_path") == "workspace.workspace_1"
    assert getattr(command, "expected_revision_id") == revision_id
    assert sequence
    assert (
        repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])["state"]
        == "succeeded"
    )
    assert (
        repository.latest_active_document_lifecycle_receipts(workspace_id=workspace.workspace_id)
        == []
    )


@pytest.mark.parametrize(
    "mutation",
    [
        None,
        "foreign_job",
        "outcome",
        "generated_revision",
        "previous_revision",
        "new_active_inventory",
    ],
)
def test_workspace_purge_retries_after_durable_receipt_without_a_second_brain_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str | None
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    from contextunity.forge.jobs.repository_purge_inventory import build_workspace_purge_payload

    source_id = uuid4()
    revision_id = uuid4()
    seed = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:purge-seed",
        revision="seed",
        payload={},
    )
    seed_claim = repository.claim(workspace_id=workspace.workspace_id, owner="seed")
    assert seed_claim is not None
    active = repository.record_document_lifecycle_receipt(
        seed_claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": f"forge:{workspace.workspace_id}:docs/retry.md",
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(source_id),
            "revision_id": str(revision_id),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    repository.complete(seed_claim, result_code="seeded")
    assert active["job_id"] == seed["job_id"]
    payload = build_workspace_purge_payload(
        workspace_id=workspace.workspace_id,
        instance_token=workspace.instance_token,
        inventory=[active],
    )
    queued = repository.admit_workspace_purge(
        workspace_id=workspace.workspace_id,
        instance_token=workspace.instance_token,
        revision="orphan-identity",
    )
    commands: list[object] = []

    class Brain:
        async def delete_document(self, *, command: object) -> object:
            commands.append(command)
            return SimpleNamespace(
                outcome="deleted",
                state="deleted",
                source_id=source_id,
                revision_id=uuid4(),
                previous_revision_id=revision_id,
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[object]:
        yield Brain()

    registry = ForgeJobRegistry()
    workspace_purge.register_workspace_purge_job(
        registry,
        repository,
        target=_admitted_purge_target(workspace),
        revalidate_orphan=lambda _target: None,
    )
    monkeypatch.setattr(workspace_purge_execution.ingestion, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(workspace_purge_execution.ingestion, "documentation_tenant", lambda: "_doc")
    complete = repository.complete
    completion_attempts = 0

    def crash_before_completion(completion_claim: ClaimedJob, *, result_code: str) -> None:
        nonlocal completion_attempts
        if completion_claim["job_id"] == queued["job_id"]:
            completion_attempts += 1
            if completion_attempts == 1:
                raise ForgeJobHandlerError("post_receipt_crash", retryable=True)
        complete(completion_claim, result_code=result_code)

    monkeypatch.setattr(repository, "complete", crash_before_completion)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    assert (
        repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])["state"]
        == "queued"
    )
    if mutation is not None:
        item = payload["items"]
        assert isinstance(item, list) and len(item) == 1
        plan_item = item[0]
        assert isinstance(plan_item, dict)
        operation_id = plan_item.get("operation_id")
        assert isinstance(operation_id, str)
        with sqlite3.connect(workspace.cache_dir / "jobs.sqlite3") as connection:
            if mutation == "foreign_job":
                connection.execute(
                    "UPDATE forge_document_lifecycle_receipts SET job_id=? WHERE operation_id=?",
                    (str(uuid4()), operation_id),
                )
            elif mutation == "outcome":
                connection.execute(
                    "UPDATE forge_document_lifecycle_receipts SET outcome='created' "
                    "WHERE operation_id=?",
                    (operation_id,),
                )
            elif mutation == "generated_revision":
                connection.execute(
                    "UPDATE forge_document_lifecycle_receipts SET revision_id=? "
                    "WHERE operation_id=?",
                    (str(uuid4()), active["operation_id"]),
                )
                connection.execute(
                    "UPDATE forge_document_lifecycle_receipts SET revision_id=? "
                    "WHERE operation_id=?",
                    (str(revision_id), operation_id),
                )
            elif mutation == "previous_revision":
                connection.execute(
                    "UPDATE forge_document_lifecycle_receipts SET previous_revision_id=? "
                    "WHERE operation_id=?",
                    (str(uuid4()), operation_id),
                )
            else:
                connection.execute(
                    "INSERT INTO forge_document_lifecycle_receipts "
                    "(operation_id,workspace_id,job_id,document_key,input_revision,"
                    "expected_revision_id,source_id,revision_id,previous_revision_id,"
                    "outcome,state,receipt_sequence,operation,accepted_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(uuid4()),
                        workspace.workspace_id,
                        queued["job_id"],
                        f"forge:{workspace.workspace_id}:docs/new-active.md",
                        "a" * 64,
                        None,
                        str(uuid4()),
                        str(uuid4()),
                        None,
                        "created",
                        "active",
                        3,
                        "create",
                        time.time(),
                    ),
                )
            connection.commit()
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-2")
    )
    assert completion_attempts == (2 if mutation is None else 1)
    assert len(commands) == 1
    status = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert status["state"] == ("succeeded" if mutation is None else "failed")
    assert status["error_code"] == (None if mutation is None else "workspace_purge_plan_conflict")


@pytest.mark.parametrize(
    ("field", "recompute_digest"),
    [("operation_id", True), ("expected_revision_id", False)],
)
def test_workspace_purge_rejects_persisted_plan_mutations_before_brain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, recompute_digest: bool
) -> None:
    from contextunity.forge.jobs.repository_purge_inventory import workspace_purge_inventory_digest

    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:purge-seed",
        revision="seed",
        payload={},
    )
    seed_claim = repository.claim(workspace_id=workspace.workspace_id, owner="seed")
    assert seed_claim is not None
    repository.record_document_lifecycle_receipt(
        seed_claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": f"forge:{workspace.workspace_id}:docs/mutated.md",
            "input_revision": "a" * 64,
            "expected_revision_id": str(uuid4()),
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    repository.complete(seed_claim, result_code="seeded")
    queued = repository.admit_workspace_purge(
        workspace_id=workspace.workspace_id,
        instance_token=workspace.instance_token,
        revision="orphan-identity",
    )
    with sqlite3.connect(workspace.cache_dir / "jobs.sqlite3") as connection:
        row = connection.execute(
            "SELECT payload_json FROM forge_jobs WHERE job_id=?", (queued["job_id"],)
        ).fetchone()
        assert row is not None
        payload_json = row[0]
        assert isinstance(payload_json, str)
        mutated = cast(dict[str, object], json.loads(payload_json))
        items = cast(list[WorkspacePurgePlanItem], mutated["items"])
        assert len(items) == 1
        cast(dict[str, object], items[0])[field] = str(uuid4())
        if recompute_digest:
            mutated["inventory_digest"] = workspace_purge_inventory_digest(items)
        connection.execute(
            "UPDATE forge_jobs SET payload_json=? WHERE job_id=?",
            (json.dumps(mutated, separators=(",", ":")), queued["job_id"]),
        )
        connection.commit()
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    brain_calls = 0

    class Brain:
        async def delete_document(self, *, command: object) -> object:
            nonlocal brain_calls
            brain_calls += 1
            raise AssertionError(f"mutated plan reached Brain: {command}")

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[object]:
        yield Brain()

    monkeypatch.setattr(workspace_purge_execution.ingestion, "open_brain_for_refresh", open_brain)
    with pytest.raises(ForgeJobHandlerError, match="invalid_workspace_purge_job"):
        asyncio.run(
            workspace_purge.execute_workspace_purge(
                claim,
                repository=repository,
                target=_admitted_purge_target(workspace),
                revalidate_orphan=lambda _target: None,
            )
        )
    assert brain_calls == 0


def test_workspace_purge_rejects_substituted_target_before_revalidation(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    common = workspace.root.stat()
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.admit_workspace_purge(
        workspace_id=workspace.workspace_id,
        instance_token=workspace.instance_token,
        revision="orphan-identity",
    )
    registry = ForgeJobRegistry()
    workspace_purge.register_workspace_purge_job(
        registry,
        repository,
        target={
            "workspace_id": "other-workspace",
            "root": str(tmp_path / "removed-worktree"),
            "common_dir": str(tmp_path),
            "common_dir_device": common.st_dev,
            "common_dir_inode": common.st_ino,
            "cache_dir": str(workspace.cache_dir),
            "instance_token": workspace.instance_token,
        },
        revalidate_orphan=lambda _target: pytest.fail("target mismatch must not revalidate"),
    )

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "workspace_target_invalid"


def test_workspace_purge_rejects_foreign_cache_before_lock_writes(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    common = workspace.root.stat()
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repository.admit_workspace_purge(
        workspace_id=workspace.workspace_id,
        instance_token=workspace.instance_token,
        revision="orphan-identity",
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    foreign_cache = tmp_path / "foreign-cache"
    foreign_cache.mkdir(mode=0o700)

    with pytest.raises(ForgeJobHandlerError, match="workspace_target_invalid"):
        asyncio.run(
            workspace_purge.execute_workspace_purge(
                claim,
                repository=repository,
                target={
                    "workspace_id": workspace.workspace_id,
                    "root": str(tmp_path / "removed-worktree"),
                    "common_dir": str(tmp_path),
                    "common_dir_device": common.st_dev,
                    "common_dir_inode": common.st_ino,
                    "cache_dir": str(foreign_cache),
                    "instance_token": workspace.instance_token,
                },
                revalidate_orphan=lambda _target: pytest.fail("foreign cache must not revalidate"),
            )
        )

    assert foreign_cache.stat().st_mode & 0o777 == 0o700
    assert not any(
        (foreign_cache / name).exists()
        for name in ("forge-jobs-worker.lock", "workspace-cache.lock")
    )


@pytest.mark.parametrize(
    ("revoke_after_preflight", "expected_state", "expected_ingests"),
    [(False, "succeeded", 1), (True, "queued", 0)],
    ids=["active_claim", "lost_after_preflight"],
)
def test_documentation_upsert_fences_claim_immediately_before_ingest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    revoke_after_preflight: bool,
    expected_state: str,
    expected_ingests: int,
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_text("# Guide\n", encoding="utf-8")
    revision = documentation_jobs._source_revision(
        workspace,
        "docs/guide.md",
        max_file_bytes=1024,
    )
    operation: documentation_jobs._Operation = {
        "operation": "upsert",
        "source_path": "docs/guide.md",
        "path": str(source),
        "service": "contextunity.docs",
        "source_group": "contextunity.docs",
        "revision": revision,
        "force": False,
    }
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload={"service": None, "force": False, "paths": [], "deleted_source_paths": []},
    )

    def operations(_claim: ClaimedJob, _workspace: LocalWorkspace) -> list[object]:
        return [operation]

    monkeypatch.setattr(documentation_jobs, "_operations", operations)
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type(
            "Config",
            (),
            {"brain_tenant": "_doc", "librarian_max_file_bytes": 1024},
        )(),
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[object]:
        yield object()

    ingests = 0

    async def ingest(*_args: object, **_kwargs: object) -> object:
        nonlocal ingests
        ingests += 1
        return type(
            "Result",
            (),
            {
                "outcome": "created",
                "state": "active",
                "previous_revision_id": None,
                "source_id": uuid4(),
                "revision_id": uuid4(),
            },
        )()

    original_assert_claim_active = repository.assert_claim_active
    assertions = 0

    def assert_claim_active(claim: ClaimedJob) -> None:
        nonlocal assertions
        assertions += 1
        original_assert_claim_active(claim)
        if revoke_after_preflight and assertions == 1:
            repository.fail(claim, error_code="simulated_lease_loss", retryable=True)

    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(documentation_jobs, "ingest_discovered_document", ingest)
    monkeypatch.setattr(repository, "assert_claim_active", assert_claim_active)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert assertions == 2
    assert ingests == expected_ingests
    assert status["state"] == expected_state


def test_documentation_plan_construction_does_not_starve_lease_heartbeat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import runner

    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:slow-plan",
        revision="revision-1",
        payload={
            "from_source_path": "docs/old.md",
            "replacement_path": "docs/new.md",
        },
    )
    renewals = 0
    original_renew = repository.renew

    def slow_operations(_claim: ClaimedJob, _workspace: LocalWorkspace) -> list[object]:
        time.sleep(0.05)
        return []

    def renew(claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        nonlocal renewals
        renewals += 1
        original_renew(claim, lease_seconds=lease_seconds)

    monkeypatch.setattr(documentation_jobs, "_operations", slow_operations)
    monkeypatch.setattr(repository, "renew", renew)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.005)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    assert renewals > 0
    assert (
        repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])["state"]
        == "succeeded"
    )


def test_documentation_rename_runs_delete_before_refresh_and_reports_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    replacement = tmp_path / "contextunity" / "docs" / "new.md"
    replacement.parent.mkdir(parents=True)
    replacement.write_text("# New\n", encoding="utf-8")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda _service, _paths: [
            {
                "rel_path": "contextunity/docs/new.md",
                "path": str(replacement),
                "service": "contextunity.core",
            }
        ],
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type(
            "Config",
            (),
            {"librarian_max_file_bytes": 1024, "monorepo_path": tmp_path},
        )(),
    )
    effects: list[str] = []

    async def delete(source_path: str, _workspace: LocalWorkspace, **_kwargs: object) -> None:
        effects.append(f"delete:{source_path}")

    async def upsert(operation: object, _workspace: LocalWorkspace, **_kwargs: object) -> None:
        effects.append("upsert")

    monkeypatch.setattr(documentation_jobs, "_delete_source", delete)
    monkeypatch.setattr(documentation_jobs, "_upsert", upsert)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:rename",
        revision="revision-1",
        payload={
            "from_source_path": "docs/old.md",
            "replacement_path": "contextunity/docs/new.md",
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    assert effects == ["delete:docs/old.md", "upsert"]
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "succeeded"
    assert status["items_total"] == 2
    assert status["items_completed"] == 2
    assert status["items_failed"] == 0


def test_documentation_transient_failure_is_retried_by_generic_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs,
        "_operations",
        lambda _claim, _workspace: [
            {
                "operation": "upsert",
                "source_path": "docs/a.md",
                "path": "/tmp/a.md",
                "service": "contextunity.core",
                "revision": "revision",
            }
        ],
    )

    async def fail(_operation: object, _workspace: LocalWorkspace, **_kwargs: object) -> None:
        raise ForgeJobHandlerError("brain_unavailable", retryable=True)

    monkeypatch.setattr(documentation_jobs, "_upsert", fail)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="revision-1",
        payload={
            "service": None,
            "force": False,
            "paths": [],
            "deleted_source_paths": [],
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "queued"
    assert status["error_code"] == "brain_unavailable"


def test_documentation_producer_uses_generic_repository_and_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(
        documentation_jobs,
        "open_job_repository",
        lambda _workspace: repository,
    )

    result = documentation_jobs.enqueue_doc_delete_job(["docs/old.md"])
    status = documentation_jobs.get_doc_job_status(result["job_id"])

    assert result["status"] == "queued"
    assert status["status"] == "queued"
    assert status["files_total"] == 0


def test_documentation_producer_uses_explicit_workspace_without_global_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs,
        "resolve_job_workspace",
        lambda: pytest.fail("explicit workspace must not be re-resolved"),
    )
    monkeypatch.setattr(
        documentation_jobs,
        "open_job_repository",
        lambda selected: repository if selected == workspace else pytest.fail("wrong workspace"),
    )

    result = documentation_jobs.enqueue_doc_refresh_job(
        paths=["docs/architecture.md"],
        workspace=workspace,
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "queued"


def test_repeated_documentation_requests_coalesce_exact_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", lambda _workspace: repository)
    paths = [f"docs/{index:02d}-{'x' * 480}.md" for index in range(64)]

    first = documentation_jobs.enqueue_doc_refresh_job(
        service=None,
        force=False,
        paths=paths,
    )
    second = documentation_jobs.enqueue_doc_refresh_job(
        service=None,
        force=False,
        paths=paths,
    )

    assert first == second
    status = repository.status(workspace_id=workspace.workspace_id, job_id=first["job_id"])
    assert status["state"] == "queued"


def test_rename_delete_failure_prevents_replacement_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    operations = [
        {
            "operation": "delete",
            "source_path": "docs/old.md",
            "path": "",
            "service": "",
            "revision": "deleted:docs/old.md",
        },
        {
            "operation": "upsert",
            "source_path": "docs/new.md",
            "path": "/tmp/new.md",
            "service": "contextunity.core",
            "revision": "new",
        },
    ]
    monkeypatch.setattr(documentation_jobs, "_operations", lambda *_args: operations)

    async def fail_delete(_source: str, _workspace: LocalWorkspace, **_kwargs: object) -> None:
        raise ForgeJobHandlerError("source_recreated", retryable=False)

    async def forbidden_upsert(*_args: object, **_kwargs: object) -> None:
        pytest.fail("replacement refresh must not run after delete failure")

    monkeypatch.setattr(documentation_jobs, "_delete_source", fail_delete)
    monkeypatch.setattr(documentation_jobs, "_upsert", forbidden_upsert)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:rename",
        revision="revision-1",
        payload={"from_source_path": "docs/old.md", "replacement_path": "docs/new.md"},
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "source_recreated"
    assert status["items_failed"] == 1


def test_persisted_documentation_payload_is_revalidated_before_discovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: pytest.fail("invalid payload must fail before discovery"),
    )
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:invalid",
        revision="revision-1",
        payload={
            "service": 42,
            "force": False,
            "paths": [],
            "deleted_source_paths": [],
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "invalid_payload"


@pytest.mark.parametrize("paths", [None, []])
def test_documentation_producer_accepts_no_argument_refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    paths: list[str] | None,
) -> None:
    workspace = _workspace(tmp_path)
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", lambda _workspace: repo)

    result = documentation_jobs.enqueue_doc_refresh_job(service=None, force=False, paths=paths)
    assert result["status"] == "queued"


def test_documentation_producer_canonicalizes_deletion_only_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def enqueue(kind: str, payload: dict[str, object], **_kwargs: object) -> dict[str, str]:
        captured.update(kind=kind, payload=payload)
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(documentation_jobs, "_enqueue", enqueue)

    result = documentation_jobs.enqueue_doc_refresh_job(deleted_source_paths=["docs/old.md"])

    assert result == {"job_id": "job-1", "status": "queued"}
    assert captured["payload"] == {
        "service": None,
        "force": False,
        "paths": None,
        "deleted_source_paths": ["docs/old.md"],
    }


def test_documentation_producer_accepts_deleted_service_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def enqueue(kind: str, payload: dict[str, object], **_kwargs: object) -> dict[str, str]:
        captured.update(kind=kind, payload=payload)
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(documentation_jobs, "_enqueue", enqueue)

    documentation_jobs.enqueue_doc_refresh_job(deleted_source_paths=["services/brain/README.md"])

    assert captured["payload"] == {
        "service": None,
        "force": False,
        "paths": None,
        "deleted_source_paths": ["services/brain/README.md"],
    }


@pytest.mark.parametrize(
    ("operation", "source_path", "error"),
    [
        ("delete", ".agents/README.md", "Invalid documentation source"),
        ("delete", "services/brain/secrets/README.md", "Invalid documentation source"),
        ("refresh", ".agents/README.md", "Invalid workspace-relative"),
        ("refresh", "services/brain/secrets/README.md", "Invalid workspace-relative"),
        ("rename", "services/brain/secrets/README.md", "Invalid workspace-relative"),
    ],
)
def test_documentation_producer_rejects_non_admissible_source(
    operation: str,
    source_path: str,
    error: str,
) -> None:
    with pytest.raises(ForgeLabInvalidArgumentError, match=error):
        if operation == "delete":
            documentation_jobs.enqueue_doc_delete_job([source_path])
        elif operation == "refresh":
            documentation_jobs.enqueue_doc_refresh_job(paths=[source_path])
        else:
            documentation_jobs.enqueue_doc_rename_job(
                from_source_path="docs/old.md",
                replacement_path=source_path,
            )


@pytest.mark.parametrize("deleted", [[], ["docs/old.md"]])
def test_documentation_worker_rejects_persisted_unscoped_refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    deleted: list[str],
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: [],
    )
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:unscoped",
        revision="revision-1",
        payload={
            "service": None,
            "force": False,
            "paths": None,
            "deleted_source_paths": deleted,
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "workspace_changed"


def test_documentation_worker_rejects_zero_source_service(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs.ingestion, "discover_docs_for_refresh", lambda *_args: []
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type("Config", (), {"monorepo_path": tmp_path, "librarian_max_file_bytes": 1024})(),
    )
    result = repo.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:empty-service",
        revision="revision-1",
        payload={
            "service": "contextunity.core",
            "force": False,
            "paths": None,
            "deleted_source_paths": [],
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repo, workspace)

    assert asyncio.run(run_forge_job_once(repo, workspace.workspace_id, registry, owner="worker-1"))
    status = repo.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "no_sources"


def test_documentation_plan_rejects_any_source_without_strict_records(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    ordinary = tmp_path / "ordinary.py"
    ordinary.write_text("def helper() -> None:\n    return None\n", encoding="utf-8")
    empty = tmp_path / "empty.py"
    empty.write_text("", encoding="utf-8")
    configuration = tmp_path / "settings.py"
    configuration.write_text("class AppConfig:\n    enabled: bool = True\n", encoding="utf-8")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: [
            {
                "rel_path": ordinary.name,
                "path": str(ordinary),
                "service": "contextunity.core",
                "source_group": "contextunity.workspace",
            },
            {
                "rel_path": configuration.name,
                "path": str(configuration),
                "service": "contextunity.core",
                "source_group": "contextunity.workspace",
            },
            {
                "rel_path": empty.name,
                "path": str(empty),
                "service": "contextunity.core",
                "source_group": "contextunity.workspace",
            },
        ],
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type(
            "Config",
            (),
            {"monorepo_path": tmp_path, "librarian_max_file_bytes": 1024},
        )(),
    )
    claim: ClaimedJob = {
        "job_id": "11111111-1111-4111-8111-111111111111",
        "workspace_id": workspace.workspace_id,
        "kind": "docs.refresh.v1",
        "resource_key": "docs:contextunity.core",
        "revision": "request-revision",
        "sequence": 1,
        "payload": {
            "service": "contextunity.core",
            "force": True,
            "paths": None,
            "deleted_source_paths": [],
        },
        "attempt": 1,
        "max_attempts": 3,
        "plan_digest": None,
        "items_total": 0,
        "items_completed": 0,
        "items_failed": 0,
        "lease_epoch": 1,
        "lease_owner": "worker-1",
    }

    with pytest.raises(ForgeJobHandlerError) as error:
        documentation_jobs._operations(claim, workspace)

    assert error.value.error_code == "invalid_source"
    assert error.value.retryable is False


def test_documentation_delete_rejects_symlinked_parent_before_receipt_lookup(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/old.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "docs").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ForgeJobHandlerError) as error:
        asyncio.run(
            documentation_jobs._delete_source(
                "docs/old.md",
                workspace,
                claim=claim,
                repository=repository,
            )
        )

    assert error.value.error_code == "source_recreated"


def test_documentation_delete_rechecks_absence_after_receipt_lookup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/recreated.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = "forge:workspace-1:docs/recreated.md"
    repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": document_key,
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    original_lookup = repository.latest_document_lifecycle_receipt
    recreated = tmp_path / "docs" / "recreated.md"

    def recreate_after_lookup(
        *, workspace_id: str, document_key: str
    ) -> DocumentLifecycleReceipt | None:
        receipt = original_lookup(
            workspace_id=workspace_id,
            document_key=document_key,
        )
        recreated.parent.mkdir()
        recreated.write_text("# Recreated\n", encoding="utf-8")
        return receipt

    monkeypatch.setattr(
        repository,
        "latest_document_lifecycle_receipt",
        recreate_after_lookup,
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "open_brain_for_refresh",
        lambda: pytest.fail("recreated source must block Brain deletion"),
    )

    with pytest.raises(ForgeJobHandlerError) as error:
        asyncio.run(
            documentation_jobs._delete_source(
                "docs/recreated.md",
                workspace,
                claim=claim,
                repository=repository,
            )
        )

    assert error.value.error_code == "source_recreated"


def test_documentation_force_is_part_of_worker_operation_plan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "a.md"
    source.parent.mkdir()
    source.write_text("# A\n", encoding="utf-8")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: [
            {
                "rel_path": "docs/a.md",
                "path": str(source),
                "service": "contextunity.docs",
            }
        ],
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type("Config", (), {"monorepo_path": tmp_path, "librarian_max_file_bytes": 1024})(),
    )
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repo.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:force",
        revision="revision-1",
        payload={
            "service": None,
            "force": False,
            "paths": ["docs/a.md"],
            "deleted_source_paths": [],
        },
    )
    claim = repo.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None

    operations = documentation_jobs._operations(claim, workspace)

    assert operations[0]["force"] is False


def test_documentation_retry_rejects_changed_operation_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    selected = {"source_path": "docs/a.md"}

    def operations(*_args: object) -> list[dict[str, str]]:
        return [
            {
                "operation": "upsert",
                "source_path": selected["source_path"],
                "path": f"/tmp/{selected['source_path']}",
                "service": "contextunity.core",
                "revision": selected["source_path"],
            }
        ]

    effects = {"count": 0}

    async def transient(*_args: object, **_kwargs: object) -> None:
        effects["count"] += 1
        raise ForgeJobHandlerError("brain_unavailable", retryable=True)

    monkeypatch.setattr(documentation_jobs, "_operations", operations)
    monkeypatch.setattr(documentation_jobs, "_upsert", transient)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="revision-1",
        payload={"service": None, "force": False, "paths": [], "deleted_source_paths": []},
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    selected["source_path"] = "docs/b.md"
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-2")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "operation_set_changed"
    assert effects["count"] == 1


def test_documentation_drift_successor_rediscovers_refresh_intent_across_reopen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload={
            "service": None,
            "force": False,
            "paths": ["docs/a.md"],
            "deleted_source_paths": [],
        },
    )
    old_operation = {
        "operation": "upsert",
        "source_path": "docs/a.md",
        "path": str(tmp_path / "docs" / "a.md"),
        "service": "contextunity.docs",
        "source_group": "contextunity.docs",
        "revision": "a" * 64,
        "force": False,
    }
    latest_operation = {**old_operation, "revision": "b" * 64}
    operation_calls: list[str] = []

    def operations(
        claim: ClaimedJob, _workspace: LocalWorkspace
    ) -> list[documentation_jobs._Operation]:
        operation_calls.append(claim["job_id"])
        if len(operation_calls) == 1:
            return [old_operation]
        return [latest_operation]

    monkeypatch.setattr(documentation_jobs, "_operations", operations)

    executed: list[documentation_jobs._Operation] = []

    async def drift_then_execute(
        operation: documentation_jobs._Operation, *_args: object, **_kwargs: object
    ) -> None:
        if not executed:
            executed.append(operation)
            raise ForgeJobHandlerError("source_revision_changed", retryable=False)
        executed.append(operation)

    monkeypatch.setattr(documentation_jobs, "_upsert", drift_then_execute)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    predecessor = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert predecessor["state"] == "superseded"
    assert predecessor["successor_job_id"] is not None
    reopened = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    successor = reopened.status(
        workspace_id=workspace.workspace_id, job_id=predecessor["successor_job_id"]
    )
    assert successor["state"] == "queued"
    assert asyncio.run(
        run_forge_job_once(reopened, workspace.workspace_id, registry, owner="worker-2")
    )
    assert not asyncio.run(
        run_forge_job_once(reopened, workspace.workspace_id, registry, owner="worker-3")
    )
    assert executed == [old_operation, latest_operation]
    assert operation_calls == [queued["job_id"], queued["job_id"], successor["job_id"]]
    assert (
        reopened.status(workspace_id=workspace.workspace_id, job_id=successor["job_id"])["state"]
        == "succeeded"
    )
    with sqlite3.connect(reopened.database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 2

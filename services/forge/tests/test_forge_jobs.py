# pyright: reportPrivateUsage=false
"""Durability, fencing, deduplication, and subscription tests for Forge jobs."""

from __future__ import annotations

import asyncio
import json
import multiprocessing
import os
import sqlite3
from pathlib import Path
from typing import Literal, Never, Protocol, cast
from uuid import uuid4

import pytest

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    DOCS_REFRESH_KIND,
    WORKSPACE_PURGE_KIND,
    ClaimedJob,
    DocumentLifecycleReceipt,
    DocumentLifecycleReceiptInput,
    WorkspacePurgePlanItem,
)
from contextunity.forge.jobs.errors import (
    ForgeJobCapacityError,
    ForgeJobConflictError,
    ForgeJobHandlerError,
    ForgeJobInvalidArgumentError,
    ForgeJobStorageError,
)
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository


def _enqueue_revision_process(database: str, revision: str) -> None:
    repository = ForgeJobRepository(Path(database))
    _enqueue(repository, revision)


class _Waitable(Protocol):
    def wait(self, timeout: float | None = None) -> bool: ...


def _open_repository_process(database: str, start: _Waitable) -> None:
    start.wait(10)
    ForgeJobRepository(Path(database))


def _replace_then_crash_process(database: str, claim: ClaimedJob) -> None:
    repository = ForgeJobRepository(Path(database))
    repository.replace_with_successor(claim, revision="revision-2", payload={})
    os._exit(0)


def _enqueue(repository: ForgeJobRepository, revision: str) -> str:
    return repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision=revision,
        payload={},
    )["job_id"]


def test_document_lifecycle_receipt_is_fenced_append_only_and_replay_exact(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    receipt: DocumentLifecycleReceiptInput = {
        "operation_id": str(uuid4()),
        "document_key": "forge:workspace-1:docs/proof.md",
        "input_revision": "a" * 64,
        "expected_revision_id": None,
        "source_id": str(uuid4()),
        "revision_id": str(uuid4()),
        "previous_revision_id": None,
        "operation": "create",
        "outcome": "created",
        "state": "active",
    }

    recorded = repository.record_document_lifecycle_receipt(claim, receipt=receipt)
    replayed = repository.record_document_lifecycle_receipt(claim, receipt=receipt)

    assert replayed == recorded
    assert recorded["receipt_sequence"] == 1
    assert (
        repository.latest_document_lifecycle_receipt(
            workspace_id="workspace-1",
            document_key="forge:workspace-1:docs/proof.md",
        )
        == recorded
    )
    with pytest.raises(ForgeJobConflictError):
        repository.record_document_lifecycle_receipt(
            claim,
            receipt={**receipt, "input_revision": "b" * 64},
        )


@pytest.mark.parametrize("field", ("source_id", "revision_id", "expected_revision_id"))
def test_receipt_rejects_noncanonical_effect_uuids(tmp_path: Path, field: str) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    receipt: dict[str, object] = {
        "operation_id": str(uuid4()),
        "document_key": "forge:workspace-1:docs/proof.md",
        "input_revision": "a" * 64,
        "expected_revision_id": str(uuid4()),
        "source_id": str(uuid4()),
        "revision_id": str(uuid4()),
        "previous_revision_id": None,
        "operation": "replace",
        "outcome": "replaced",
        "state": "active",
    }
    value = receipt[field]
    assert isinstance(value, str)

    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.record_document_lifecycle_receipt(
            claim,
            receipt=cast(DocumentLifecycleReceiptInput, {**receipt, field: value.upper()}),
        )
    assert repository.latest_active_document_lifecycle_receipts(workspace_id="workspace-1") == []


def test_workspace_purge_payload_is_persisted_on_the_existing_job_row(tmp_path: Path) -> None:
    from contextunity.forge.jobs.repository_purge_inventory import build_workspace_purge_payload

    inventory: list[DocumentLifecycleReceipt] = [
        {
            "operation_id": str(uuid4()),
            "workspace_id": "workspace-1",
            "job_id": str(uuid4()),
            "document_key": "forge:workspace-1:docs/proof.md",
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
            "receipt_sequence": 1,
            "accepted_at": 1.0,
        }
    ]
    payload = build_workspace_purge_payload(
        workspace_id="workspace-1", instance_token="instance-1", inventory=inventory
    )
    assert payload == build_workspace_purge_payload(
        workspace_id="workspace-1", instance_token="instance-1", inventory=inventory
    )
    digest = payload["inventory_digest"]
    items = payload["items"]
    assert isinstance(digest, str)
    assert isinstance(items, list)

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.enqueue(
            workspace_id="workspace-1",
            kind=WORKSPACE_PURGE_KIND,
            resource_key="workspace-purge",
            revision="orphan-identity",
            payload=payload,
        )
    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.enqueue(
            workspace_id="workspace-1",
            kind=CODE_MAP_REFRESH_KIND,
            resource_key="exclusive",
            revision="exclusive",
            payload={},
            exclusive_workspace=True,
        )
    seed = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="seed",
        revision="seed",
        payload={},
    )
    claim = repository.claim_job(
        job_id=seed["job_id"], workspace_id="workspace-1", owner="worker-1"
    )
    assert claim is not None
    active = repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": inventory[0]["operation_id"],
            "document_key": inventory[0]["document_key"],
            "input_revision": inventory[0]["input_revision"],
            "expected_revision_id": inventory[0]["expected_revision_id"],
            "source_id": inventory[0]["source_id"],
            "revision_id": inventory[0]["revision_id"],
            "previous_revision_id": inventory[0]["previous_revision_id"],
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    repository.complete(claim, result_code="seeded")
    queued = repository.admit_workspace_purge(
        workspace_id="workspace-1", instance_token="instance-1", revision="orphan-identity"
    )
    claim = repository.claim_job(
        job_id=queued["job_id"], workspace_id="workspace-1", owner="worker-1"
    )
    assert claim is not None
    assert claim["payload"] == build_workspace_purge_payload(
        workspace_id="workspace-1", instance_token="instance-1", inventory=[active]
    )
    assert claim["payload"] == payload
    repository.bind_plan(claim, plan_digest=digest, items_total=len(items))

    with sqlite3.connect(tmp_path / "jobs.sqlite3") as connection:
        row = connection.execute(
            "SELECT plan_digest,items_total FROM forge_jobs WHERE job_id=?", (queued["job_id"],)
        ).fetchone()
    assert row == (digest, 1)


def test_workspace_purge_rejects_post_success_canonical_plan_mutation(tmp_path: Path) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.repository_purge_inventory import (
        build_workspace_purge_payload,
        workspace_purge_inventory_digest,
    )
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace

    workspace_id = "workspace-1"
    cache_parent = tmp_path / "workspaces"
    cache_dir = cache_parent / workspace_id
    root = tmp_path / "orphan"
    common_dir = tmp_path / "common"
    cache_parent.mkdir(mode=0o700)
    cache_dir.mkdir(mode=0o700)
    root.mkdir()
    common_dir.mkdir()
    common = common_dir.stat()
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(root),
        "common_dir": str(common_dir),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "instance_token": "instance-1",
    }
    inventory: list[DocumentLifecycleReceipt] = [
        {
            "operation_id": str(uuid4()),
            "workspace_id": workspace_id,
            "job_id": str(uuid4()),
            "document_key": f"forge:{workspace_id}:docs/original.md",
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
            "receipt_sequence": 1,
            "accepted_at": 1.0,
        }
    ]
    repository = ForgeJobRepository(cache_dir / "forge-jobs.sqlite3")
    seed = repository.enqueue(
        workspace_id=workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="seed",
        revision="seed",
        payload={},
    )
    seed_claim = repository.claim_job(
        job_id=seed["job_id"], workspace_id=workspace_id, owner="worker-1"
    )
    assert seed_claim is not None
    active = repository.record_document_lifecycle_receipt(
        seed_claim,
        receipt={
            "operation_id": inventory[0]["operation_id"],
            "document_key": inventory[0]["document_key"],
            "input_revision": inventory[0]["input_revision"],
            "expected_revision_id": inventory[0]["expected_revision_id"],
            "source_id": inventory[0]["source_id"],
            "revision_id": inventory[0]["revision_id"],
            "previous_revision_id": inventory[0]["previous_revision_id"],
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    repository.complete(seed_claim, result_code="seeded")
    queued = repository.admit_workspace_purge(
        workspace_id=workspace_id,
        instance_token="instance-1",
        revision="orphan-identity",
    )
    claim = repository.claim(workspace_id=workspace_id, owner="worker-1")
    assert claim is not None
    payload = claim["payload"]
    digest = payload["inventory_digest"]
    assert isinstance(digest, str)
    assert payload == build_workspace_purge_payload(
        workspace_id=workspace_id, instance_token="instance-1", inventory=[active]
    )
    repository.bind_plan(claim, plan_digest=digest, items_total=len(inventory))
    repository.update_progress(claim, items_total=1, items_completed=1, items_failed=0)
    repository.complete(claim, result_code="workspace_purged")
    assert repository.workspace_purge_authority(workspace_id=workspace_id, job_id=queued["job_id"])

    mutated = cast(dict[str, object], json.loads(json.dumps(payload)))
    items = cast(list[WorkspacePurgePlanItem], mutated["items"])
    assert len(items) == 1
    item = items[0]
    item["document_key"] = f"forge:{workspace_id}:docs/mutated.md"
    digest = workspace_purge_inventory_digest(items)
    mutated["inventory_digest"] = digest
    with sqlite3.connect(cache_dir / "forge-jobs.sqlite3") as connection:
        connection.execute(
            "UPDATE forge_jobs SET payload_json=?,plan_digest=? WHERE job_id=?",
            (json.dumps(mutated, separators=(",", ":")), digest, queued["job_id"]),
        )
        connection.commit()

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.finalize_workspace_purge(
            target, cache_parent=cache_parent, job_id=queued["job_id"]
        )

    assert (cache_dir / "forge-jobs.sqlite3").is_file()
    assert not any(cache_parent.glob(f".{workspace_id}.*.purging"))


def test_workspace_purge_admission_snapshots_receipts_and_rejects_active_jobs(
    tmp_path: Path,
) -> None:
    from contextunity.forge.jobs.repository_purge_inventory import build_workspace_purge_payload

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    competing = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:active",
        revision="active",
        payload={},
    )

    with pytest.raises(ForgeJobCapacityError):
        repository.admit_workspace_purge(
            workspace_id="workspace-1",
            instance_token="instance-1",
            revision="orphan-identity",
        )

    claim = repository.claim_job(
        job_id=competing["job_id"], workspace_id="workspace-1", owner="worker-1"
    )
    assert claim is not None
    active = repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": "forge:workspace-1:docs/proof.md",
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
    repository.complete(claim, result_code="seeded")

    admitted = repository.admit_workspace_purge(
        workspace_id="workspace-1",
        instance_token="instance-1",
        revision="orphan-identity",
    )
    with pytest.raises(ForgeJobCapacityError):
        repository.enqueue(
            workspace_id="workspace-1",
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:blocked",
            revision="blocked",
            payload={},
        )
    purge_claim = repository.claim_job(
        job_id=admitted["job_id"], workspace_id="workspace-1", owner="worker-2"
    )
    assert purge_claim is not None
    assert purge_claim["payload"] == build_workspace_purge_payload(
        workspace_id="workspace-1", instance_token="instance-1", inventory=[active]
    )


def test_terminal_workspace_purge_fences_normal_jobs_until_finalization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_admission, workspace_purge_finalization
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace

    workspace_id = "workspace-1"
    cache_parent = tmp_path / "workspaces"
    cache_dir = cache_parent / workspace_id
    root = tmp_path / "orphan"
    common_dir = tmp_path / "common"
    cache_parent.mkdir(mode=0o700)
    cache_dir.mkdir(mode=0o700)
    root.mkdir()
    common_dir.mkdir()
    common = common_dir.stat()
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(root),
        "common_dir": str(common_dir),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "instance_token": "instance-1",
    }
    database = cache_dir / "forge-jobs.sqlite3"
    repository = ForgeJobRepository(database)
    admitted = repository.admit_workspace_purge(
        workspace_id=workspace_id,
        instance_token="instance-1",
        revision="orphan-identity",
    )
    purge_claim = repository.claim_job(
        job_id=admitted["job_id"], workspace_id=workspace_id, owner="worker-1"
    )
    assert purge_claim is not None
    digest = purge_claim["payload"]["inventory_digest"]
    assert isinstance(digest, str)
    repository.bind_plan(purge_claim, plan_digest=digest, items_total=0)
    repository.update_progress(purge_claim, items_total=0, items_completed=0, items_failed=0)
    repository.complete(purge_claim, result_code="workspace_purged")

    with pytest.raises(ForgeJobCapacityError):
        repository.enqueue(
            workspace_id=workspace_id,
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:blocked",
            revision="blocked",
            payload={},
        )

    def no_purge_fence(_: sqlite3.Connection, __: str) -> bool:
        return False

    # Model a queued job admitted by an older worker before this terminal fence.
    with monkeypatch.context() as patched:
        patched.setattr(repository_admission, "workspace_purge_fence", no_purge_fence)
        competing = repository.enqueue(
            workspace_id=workspace_id,
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:competing",
            revision="competing",
            payload={},
        )
    assert (
        repository.claim_job(
            job_id=competing["job_id"], workspace_id=workspace_id, owner="worker-2"
        )
        is None
    )

    finalized = workspace_purge_finalization.finalize_workspace_purge(
        target, cache_parent=cache_parent, job_id=admitted["job_id"]
    )
    assert finalized["job_id"] == admitted["job_id"]
    assert not database.exists()
    assert not cache_dir.exists()
    assert not any(cache_parent.glob(f".{workspace_id}.*.purging"))


def test_malformed_terminal_purge_authority_still_fences_normal_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_admission

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    admitted = repository.admit_workspace_purge(
        workspace_id="workspace-1", instance_token="instance-1", revision="orphan-identity"
    )
    purge_claim = repository.claim_job(
        job_id=admitted["job_id"], workspace_id="workspace-1", owner="worker-1"
    )
    assert purge_claim is not None
    digest = purge_claim["payload"]["inventory_digest"]
    assert isinstance(digest, str)
    repository.bind_plan(purge_claim, plan_digest=digest, items_total=0)
    repository.update_progress(purge_claim, items_total=0, items_completed=0, items_failed=0)
    repository.complete(purge_claim, result_code="workspace_purged")

    with sqlite3.connect(repository.database) as connection:
        connection.execute(
            "UPDATE forge_jobs SET payload_json='{}' WHERE job_id=?", (admitted["job_id"],)
        )
        connection.commit()

    assert (
        repository.workspace_purge_authority(workspace_id="workspace-1", job_id=admitted["job_id"])
        is None
    )
    with pytest.raises(ForgeJobCapacityError):
        repository.enqueue(
            workspace_id="workspace-1",
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:blocked",
            revision="blocked",
            payload={},
        )

    def no_purge_fence(_: sqlite3.Connection, __: str) -> bool:
        return False

    with monkeypatch.context() as patched:
        patched.setattr(repository_admission, "workspace_purge_fence", no_purge_fence)
        competing = repository.enqueue(
            workspace_id="workspace-1",
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:competing",
            revision="competing",
            payload={},
        )
    assert (
        repository.claim_job(
            job_id=competing["job_id"], workspace_id="workspace-1", owner="worker-2"
        )
        is None
    )


def test_empty_tombstone_recovery_requires_the_exact_instance_token_hash(tmp_path: Path) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.repository_purge_inventory import workspace_purge_tombstone_name
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace

    workspace_id = "workspace-1"
    cache_parent = tmp_path / "workspaces"
    cache_dir = cache_parent / workspace_id
    root = tmp_path / "orphan"
    common_dir = tmp_path / "common"
    cache_parent.mkdir(mode=0o700)
    cache_dir.mkdir(mode=0o700)
    root.mkdir()
    common_dir.mkdir()
    common = common_dir.stat()
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(root),
        "common_dir": str(common_dir),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "instance_token": "instance-1",
    }
    wrong_tombstone = cache_parent / workspace_purge_tombstone_name(
        workspace_id=workspace_id, instance_token="instance-2"
    )
    wrong_tombstone.mkdir(mode=0o700)

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.discover_workspace_purge_finalization(
            cache_parent, workspace_id
        )
    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.resume_workspace_purge_finalization(
            {"workspace_id": workspace_id, "tombstone": wrong_tombstone.name, "job_id": None},
            cache_parent=cache_parent,
        )
    assert wrong_tombstone.is_dir()

    wrong_tombstone.rmdir()
    tombstone = cache_parent / workspace_purge_tombstone_name(
        workspace_id=workspace_id, instance_token=target["instance_token"]
    )
    tombstone.mkdir(mode=0o700)
    finalized = workspace_purge_finalization.finalize_workspace_purge(
        target, cache_parent=cache_parent, job_id=str(uuid4())
    )
    assert finalized["tombstone"] == tombstone.name
    assert not tombstone.exists()


@pytest.mark.parametrize("field", ("source_id", "revision_id", "expected_revision_id"))
def test_purge_rejects_noncanonical_effect_uuids_before_brain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    from contextunity.forge.jobs import workspace_purge_execution
    from contextunity.forge.jobs.repository_purge_inventory import (
        workspace_purge_inventory_digest,
        workspace_purge_operation_id,
    )
    from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace

    workspace_id = "workspace-1"
    cache_parent = tmp_path / "workspaces"
    cache_dir = cache_parent / workspace_id
    root = tmp_path / "orphan"
    common_dir = tmp_path / "common"
    cache_parent.mkdir(mode=0o700)
    cache_dir.mkdir(mode=0o700)
    root.mkdir()
    common_dir.mkdir()
    common = common_dir.stat()
    target: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(root),
        "common_dir": str(common_dir),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir),
        "instance_token": "instance-1",
    }
    repository = ForgeJobRepository(cache_dir / "forge-jobs.sqlite3")
    seed = repository.enqueue(
        workspace_id=workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="seed",
        revision="seed",
        payload={},
    )
    seed_claim = repository.claim_job(
        job_id=seed["job_id"], workspace_id=workspace_id, owner="worker-1"
    )
    assert seed_claim is not None
    repository.record_document_lifecycle_receipt(
        seed_claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": f"forge:{workspace_id}:docs/proof.md",
            "input_revision": "a" * 64,
            "expected_revision_id": str(uuid4()),
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "replace",
            "outcome": "replaced",
            "state": "active",
        },
    )
    repository.complete(seed_claim, result_code="seeded")
    admitted = repository.admit_workspace_purge(
        workspace_id=workspace_id, instance_token="instance-1", revision="orphan-identity"
    )
    with sqlite3.connect(repository.database) as connection:
        row = connection.execute(
            "SELECT payload_json FROM forge_jobs WHERE job_id=?", (admitted["job_id"],)
        ).fetchone()
        assert row is not None
        payload = cast(dict[str, object], json.loads(str(row[0])))
        items = cast(list[WorkspacePurgePlanItem], payload["items"])
        item = cast(dict[str, str], items[0])
        value = item[field]
        assert isinstance(value, str)
        item[field] = value.upper()
        if field == "revision_id":
            item["operation_id"] = workspace_purge_operation_id(
                workspace_id=workspace_id,
                instance_token="instance-1",
                document_key=item["document_key"],
                revision_id=item["revision_id"],
            )
        payload["inventory_digest"] = workspace_purge_inventory_digest(items)
        connection.execute(
            "UPDATE forge_jobs SET payload_json=? WHERE job_id=?",
            (json.dumps(payload, separators=(",", ":")), admitted["job_id"]),
        )
        connection.commit()
    claim = repository.claim_job(
        job_id=admitted["job_id"], workspace_id=workspace_id, owner="worker-2"
    )
    assert claim is not None
    monkeypatch.setattr(
        workspace_purge_execution.ingestion,
        "open_brain_for_refresh",
        lambda: pytest.fail("noncanonical UUID must fail before Brain"),
    )

    with pytest.raises(ForgeJobHandlerError, match="invalid_workspace_purge_job"):
        asyncio.run(
            workspace_purge_execution.execute_workspace_purge(
                claim,
                repository=repository,
                target=target,
                revalidate_orphan=lambda _target: None,
            )
        )


def test_latest_active_lifecycle_inventory_is_exact_and_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_receipts

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="receipt-seed",
        revision="receipt-seed",
        payload={},
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None

    def receipt(
        document_key: str, state: Literal["active", "deleted"] = "active"
    ) -> DocumentLifecycleReceiptInput:
        return {
            "operation_id": str(uuid4()),
            "document_key": document_key,
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "create" if state == "active" else "delete",
            "outcome": "created" if state == "active" else "deleted",
            "state": state,
        }

    first = receipt("forge:workspace-1:docs/a.md")
    deleted = receipt("forge:workspace-1:docs/b.md")
    repository.record_document_lifecycle_receipt(claim, receipt=first)
    repository.record_document_lifecycle_receipt(claim, receipt=deleted)
    deleted_current: DocumentLifecycleReceiptInput = {
        "operation_id": str(uuid4()),
        "document_key": deleted["document_key"],
        "input_revision": deleted["input_revision"],
        "expected_revision_id": deleted["revision_id"],
        "source_id": deleted["source_id"],
        "revision_id": str(uuid4()),
        "previous_revision_id": deleted["revision_id"],
        "operation": "delete",
        "outcome": "deleted",
        "state": "deleted",
    }
    repository.record_document_lifecycle_receipt(claim, receipt=deleted_current)

    assert [
        item["document_key"]
        for item in repository.latest_active_document_lifecycle_receipts(workspace_id="workspace-1")
    ] == ["forge:workspace-1:docs/a.md"]

    monkeypatch.setattr(repository_receipts, "MAX_PURGE_RECEIPTS", 1)
    repository.record_document_lifecycle_receipt(
        claim, receipt=receipt("forge:workspace-1:docs/c.md")
    )
    with pytest.raises(ForgeJobCapacityError):
        repository.latest_active_document_lifecycle_receipts(workspace_id="workspace-1")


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


def test_repository_closes_every_connection_after_public_operations(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = _enqueue(repository, "revision-1")

    with repository._connect() as connection:
        assert connection.execute("SELECT 1").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")

    for _ in range(100):
        assert repository.status(workspace_id="workspace-1", job_id=job_id) is not None

    if Path("/proc/self/fd").is_dir():
        open_database_fds = []
        for descriptor in Path("/proc/self/fd").iterdir():
            try:
                if descriptor.resolve() == database.resolve():
                    open_database_fds.append(descriptor)
            except OSError:
                continue
        assert open_database_fds == []


def test_repository_rejects_incomplete_owned_schema(tmp_path: Path) -> None:
    incomplete = tmp_path / "incomplete.sqlite3"
    with sqlite3.connect(incomplete) as connection:
        connection.execute(
            "CREATE TABLE forge_jobs("
            "job_id TEXT PRIMARY KEY,workspace_id TEXT,kind TEXT,resource_key TEXT,"
            "revision TEXT,sequence INTEGER,state TEXT,lease_epoch INTEGER,created_at REAL)"
        )
    incomplete.chmod(0o600)

    with pytest.raises(ForgeJobStorageError, match="Incomplete|schema"):
        ForgeJobRepository(incomplete)


def test_repository_rejects_weakened_admission_index(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)
    with sqlite3.connect(database) as connection:
        connection.execute("DROP INDEX forge_jobs_admission")
        connection.execute(
            "CREATE INDEX forge_jobs_admission ON forge_jobs(workspace_id,admission_seq)"
        )

    with pytest.raises(ForgeJobStorageError, match="schema|indexes"):
        ForgeJobRepository(database)


def test_repository_rejects_prior_schema_without_mutating_bytes(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE legacy_jobs(job_id TEXT PRIMARY KEY)")
        connection.execute("PRAGMA user_version=7")
    database.chmod(0o600)
    before = database.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="Unsupported|schema"):
        ForgeJobRepository(database)

    assert database.read_bytes() == before


def test_repository_fresh_creation_has_canonical_schema(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)

    with sqlite3.connect(database) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        columns = {row[1] for row in connection.execute("PRAGMA table_info(forge_jobs)")}
        claim_index = tuple(
            row[2] for row in connection.execute("PRAGMA index_info(forge_jobs_claim)")
        )

    assert version == 1
    assert {"ready_at", "first_requested_at", "last_requested_at"} <= columns
    assert claim_index == ("workspace_id", "state", "ready_at", "admission_seq")


def test_concurrent_first_open_converges_on_canonical_schema(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    context = multiprocessing.get_context("spawn")
    start = context.Event()
    processes = [
        context.Process(target=_open_repository_process, args=(str(database), start))
        for _ in range(8)
    ]
    for process in processes:
        process.start()
    start.set()
    for process in processes:
        process.join(15)
        assert process.exitcode == 0

    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1


def test_repository_delete_and_reopen_recreates_canonical_schema(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    _enqueue(repository, "revision-1")
    database.unlink()

    ForgeJobRepository(database)

    with sqlite3.connect(database) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        count = connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0]
    assert version == 1
    assert count == 0


@pytest.mark.parametrize("object_kind", ["view", "trigger"])
def test_repository_rejects_nonpristine_object_only_database_unchanged(
    tmp_path: Path,
    object_kind: str,
) -> None:
    database = tmp_path / f"{object_kind}.sqlite3"
    with sqlite3.connect(database) as connection:
        if object_kind == "view":
            connection.execute("CREATE VIEW unexpected AS SELECT 1 AS value")
        else:
            connection.execute("PRAGMA writable_schema=ON")
            connection.execute(
                "INSERT INTO sqlite_master(type,name,tbl_name,rootpage,sql) "
                "VALUES ('trigger','unexpected','missing',0,"
                "'CREATE TRIGGER unexpected AFTER INSERT ON missing BEGIN SELECT 1; END')"
            )
            connection.execute("PRAGMA writable_schema=OFF")
    database.chmod(0o600)
    before = database.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="schema|unavailable|invalid"):
        ForgeJobRepository(database)

    assert database.read_bytes() == before


def test_repository_rejects_weakened_receipt_constraint_and_trigger(tmp_path: Path) -> None:
    weakened = tmp_path / "weakened.sqlite3"
    ForgeJobRepository(weakened)
    with sqlite3.connect(weakened) as connection:
        connection.execute("PRAGMA writable_schema=ON")
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='forge_document_lifecycle_receipts'"
        ).fetchone()
        assert row is not None
        connection.execute(
            "UPDATE sqlite_master SET sql=? WHERE type='table' "
            "AND name='forge_document_lifecycle_receipts'",
            (str(row[0]).replace("CHECK(state IN ('active','deleted'))", "CHECK(1)"),),
        )
        connection.execute("PRAGMA writable_schema=OFF")
    with pytest.raises(ForgeJobStorageError, match="schema"):
        ForgeJobRepository(weakened)

    triggered = tmp_path / "triggered.sqlite3"
    ForgeJobRepository(triggered)
    with sqlite3.connect(triggered) as connection:
        connection.execute(
            "CREATE TRIGGER unexpected AFTER INSERT ON forge_document_lifecycle_receipts "
            "BEGIN SELECT 1; END"
        )
    with pytest.raises(ForgeJobStorageError, match="schema|triggers"):
        ForgeJobRepository(triggered)


def test_repository_rejects_corrupt_foreign_and_future_schema(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not sqlite")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(corrupt)

    foreign = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign) as connection:
        connection.execute("CREATE TABLE unrelated(value TEXT)")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(foreign)

    future = tmp_path / "future.sqlite3"
    with sqlite3.connect(future) as connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(future)


def test_repository_rejects_symlinked_database(tmp_path: Path) -> None:
    target = tmp_path / "target.sqlite3"
    target.touch()
    link = tmp_path / "jobs.sqlite3"
    link.symlink_to(target)
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(link)


@pytest.mark.parametrize("mutation", ["symlink", "replacement", "manifest"])
def test_repository_rejects_cache_directory_mutation_without_external_write(
    tmp_path: Path, mutation: str
) -> None:
    """The repository must keep every SQLite write inside its initially bound cache descriptor."""
    workspace_id = "a" * 24
    cache_dir = tmp_path / workspace_id
    cache_dir.mkdir(mode=0o700)
    manifest = cache_dir / "workspace-manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "common_dir": str(tmp_path / "common"),
                "common_dir_device": 1,
                "common_dir_inode": 2,
                "instance_token": "instance-1",
                "root": str(tmp_path / "root"),
                "version": 1,
                "workspace_id": workspace_id,
            }
        ),
        encoding="utf-8",
    )
    manifest.chmod(0o600)
    database = cache_dir / "forge-jobs.sqlite3"
    repository = ForgeJobRepository(database)
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    if mutation == "symlink":
        cache_dir.rename(tmp_path / "bound-cache")
        cache_dir.symlink_to(outside, target_is_directory=True)
    elif mutation == "replacement":
        cache_dir.rename(tmp_path / "bound-cache")
        cache_dir.mkdir(mode=0o700)
    else:
        manifest.write_text("{}", encoding="utf-8")
        manifest.chmod(0o600)

    with pytest.raises(ForgeJobStorageError, match="directory|manifest"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))

    assert not (outside / "forge-jobs.sqlite3").exists()
    if mutation == "replacement":
        assert not (cache_dir / "forge-jobs.sqlite3").exists()


def test_repository_rejects_replaced_database_before_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The instance-bound descriptor identity rejects a swap before SQLite gets a path."""
    from contextunity.forge.jobs import repository_storage

    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    replacement = tmp_path / "replacement.sqlite3"
    with sqlite3.connect(replacement) as connection:
        connection.execute("CREATE TABLE unrelated(value TEXT)")
    replacement.chmod(0o600)
    replacement.replace(database)

    def fail_connect(*_args: object, **_kwargs: object) -> Never:
        pytest.fail("replaced database reached sqlite3.connect")

    monkeypatch.setattr(repository_storage.sqlite3, "connect", fail_connect)

    with pytest.raises(ForgeJobStorageError, match="replaced"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
def test_repository_rejects_unsafe_sidecar_before_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    from contextunity.forge.jobs import repository_storage

    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    target = tmp_path / f"sidecar-target{suffix}"
    target.write_bytes(b"sidecar")
    target.chmod(0o600)
    database.with_name(f"{database.name}{suffix}").symlink_to(target)

    def fail_connect(*_args: object, **_kwargs: object) -> Never:
        pytest.fail("unsafe sidecar reached sqlite3.connect")

    monkeypatch.setattr(repository_storage.sqlite3, "connect", fail_connect)

    with pytest.raises(ForgeJobStorageError):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


def test_repository_rejects_replaced_sidecar_after_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_storage

    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    sidecar = database.with_name(f"{database.name}-wal")
    sidecar.write_bytes(b"before")
    sidecar.chmod(0o600)
    replacement = tmp_path / "replacement-wal"
    replacement.write_bytes(b"after")
    replacement.chmod(0o600)

    class Connection:
        def close(self) -> None:
            pass

    def replace_sidecar(*_args: object, **_kwargs: object) -> Connection:
        replacement.replace(sidecar)
        return Connection()

    monkeypatch.setattr(repository_storage.sqlite3, "connect", replace_sidecar)

    with pytest.raises(ForgeJobStorageError, match="sidecar was replaced"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


def test_fenced_effect_rejects_expired_claim_before_physical_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_claims, repository_fencing

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_fencing.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=1.0)
    assert claim is not None
    effects: list[str] = []
    now[0] = 101.0

    def effect() -> None:
        effects.append("published")

    with pytest.raises(ForgeJobConflictError):
        repository.complete_with_fenced_effect(
            claim,
            result_code="published",
            effect=effect,
            rollback=lambda: effects.append("rolled_back"),
        )

    assert effects == []
    assert repository.status(workspace_id="workspace-1", job_id=job_id)["state"] == "running"


def test_refresh_artifact_enumeration_rejects_over_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import code_map_publication

    monkeypatch.setattr(code_map_publication, "MAX_CODE_MAP_ARTIFACTS", 1)
    (tmp_path / ".code-map.first.sqlite").touch()
    (tmp_path / ".code-map.second.sqlite").touch()

    with pytest.raises(ForgeJobHandlerError, match="artifact_limit"):
        code_map_publication.refresh_artifacts(tmp_path)


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm"])
def test_repository_rejects_insecure_storage_mode_before_use(tmp_path: Path, suffix: str) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)
    target = database.with_name(f"{database.name}{suffix}")
    if not target.exists():
        target.write_bytes(b"sidecar")
    target.chmod(0o644)
    before = target.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="permissions"):
        ForgeJobRepository(database)

    assert target.read_bytes() == before
    assert target.stat().st_mode & 0o777 == 0o644


def test_registry_is_closed_and_rejects_duplicate_handlers() -> None:
    registry = ForgeJobRegistry()

    async def handler(_claim: ClaimedJob) -> None:
        return None

    with pytest.raises(ForgeJobInvalidArgumentError):
        registry.register("caller.selected.kind", handler)
    registry.register(CODE_MAP_REFRESH_KIND, handler)
    registry.register(WORKSPACE_PURGE_KIND, handler)
    with pytest.raises(ForgeJobInvalidArgumentError):
        registry.register(CODE_MAP_REFRESH_KIND, handler)


def test_enqueue_deduplicates_exact_revision_and_supersedes_queued_successor(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")

    first = _enqueue(repository, "revision-1")
    duplicate = _enqueue(repository, "revision-1")
    second = _enqueue(repository, "revision-2")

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


def test_running_job_has_at_most_one_queued_successor(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == first

    second = _enqueue(repository, "revision-2")
    third = _enqueue(repository, "revision-3")

    assert repository.status(workspace_id="workspace-1", job_id=first)["state"] == "running"
    assert repository.status(workspace_id="workspace-1", job_id=second)["state"] == "superseded"
    assert repository.status(workspace_id="workspace-1", job_id=third)["state"] == "queued"


def test_twenty_revision_cross_process_burst_keeps_one_running_and_one_successor(
    tmp_path: Path,
) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    running_id = _enqueue(repository, "revision-0")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == running_id

    context = multiprocessing.get_context("spawn")
    processes = [
        context.Process(
            target=_enqueue_revision_process,
            args=(str(database), f"revision-{revision}"),
        )
        for revision in range(1, 21)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(15)
        assert process.exitcode == 0

    with sqlite3.connect(database) as connection:
        states = dict(connection.execute("SELECT state,count(*) FROM forge_jobs GROUP BY state"))
        successor = connection.execute(
            "SELECT revision FROM forge_jobs WHERE state='queued'"
        ).fetchone()
    assert states == {"queued": 1, "running": 1, "superseded": 19}
    assert successor is not None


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


def test_expired_lease_is_recovered_and_old_epoch_is_fenced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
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
    job_id = _enqueue(repository, "revision-1")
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


def test_replace_with_successor_is_atomic_and_fenced(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    successor = repository.replace_with_successor(
        claim,
        revision="revision-2",
        payload={},
    )
    predecessor = repository.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "superseded"
    assert predecessor["result_code"] == "newer_revision"
    assert predecessor["successor_job_id"] == successor["job_id"]
    assert predecessor["successor_state"] == "queued"
    assert (
        repository.status(workspace_id="workspace-1", job_id=successor["job_id"])["state"]
        == "queued"
    )
    with pytest.raises(ForgeJobConflictError):
        repository.replace_with_successor(claim, revision="revision-3", payload={})


def test_replace_with_successor_replays_equal_revision_after_reopen(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None

    successor = repository.replace_with_successor(claim, revision="revision-2", payload={})
    reopened = ForgeJobRepository(database)
    replayed = reopened.replace_with_successor(claim, revision="revision-2", payload={})

    assert replayed == {**successor, "deduplicated": True}
    reopened_predecessor = reopened.status(workspace_id="workspace-1", job_id=first)
    assert reopened_predecessor["successor_job_id"] == successor["job_id"]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 2


def test_successor_link_survives_worker_crash_after_atomic_replacement(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    worker = multiprocessing.Process(
        target=_replace_then_crash_process,
        args=(str(database), claim),
    )
    worker.start()
    worker.join(timeout=10)
    assert worker.exitcode == 0

    reopened = ForgeJobRepository(database)
    predecessor = reopened.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "superseded"
    assert predecessor["successor_job_id"] is not None
    assert (
        reopened.status(workspace_id="workspace-1", job_id=predecessor["successor_job_id"])["state"]
        == "queued"
    )


def test_expired_claim_cannot_create_or_link_successor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_admission

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=1.0)
    assert claim is not None
    now[0] = 101.0

    with pytest.raises(ForgeJobConflictError):
        repository.replace_with_successor(claim, revision="revision-2", payload={})

    predecessor = repository.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "running"
    assert predecessor["successor_job_id"] is None


def test_same_documentation_plan_does_not_mutate_or_admit_successor(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:refresh",
        revision="request-revision",
        payload={"service": None, "force": False, "paths": None, "deleted_source_paths": []},
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.bind_plan(claim, plan_digest="a" * 64, items_total=1)

    result = repository.replace_with_successor(
        claim,
        revision="a" * 64,
        payload=claim["payload"],
        candidate_plan_digest="a" * 64,
    )

    assert result["outcome"] == "same_plan"
    status = repository.status(workspace_id="workspace-1", job_id=first["job_id"])
    assert status["state"] == "running"
    assert status["successor_job_id"] is None
    with sqlite3.connect(repository.database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 1


def test_noncanonical_schema_rejects_without_losing_jobs(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = _enqueue(repository, "revision-1")
    with sqlite3.connect(database) as connection:
        connection.execute("DROP INDEX forge_jobs_claim")
        connection.execute("ALTER TABLE forge_jobs DROP COLUMN successor_job_id")
        connection.execute(
            "CREATE INDEX forge_jobs_claim ON forge_jobs(workspace_id,state,ready_at,admission_seq)"
        )
        connection.execute("PRAGMA user_version=6")

    before = database.read_bytes()
    with pytest.raises(ForgeJobStorageError, match="Unsupported"):
        ForgeJobRepository(database)
    assert database.read_bytes() == before
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT revision FROM forge_jobs WHERE job_id=?", (job_id,)
        ).fetchone() == ("revision-1",)


def test_successor_replacement_prunes_terminal_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage

    monkeypatch.setattr(repository_storage, "MAX_TERMINAL_JOBS", 1)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-0")
    for index in range(1, 6):
        claim = repository.claim(workspace_id="workspace-1", owner=f"worker-{index}")
        assert claim is not None
        repository.replace_with_successor(
            claim,
            revision=f"revision-{index}",
            payload={},
        )

    with sqlite3.connect(repository.database) as connection:
        terminal_count = connection.execute(
            "SELECT count(*) FROM forge_jobs WHERE state IN ('succeeded','failed','superseded')"
        ).fetchone()[0]
        event_count = connection.execute("SELECT count(*) FROM forge_job_events").fetchone()[0]
    assert terminal_count <= 1
    assert event_count <= 4


def test_claim_quarantines_malformed_payload_and_continues(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    poison = _enqueue(repository, "revision-1")
    valid = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-2",
        revision="revision-2",
        payload={},
    )["job_id"]
    with sqlite3.connect(repository.database) as connection:
        connection.execute(
            "UPDATE forge_jobs SET payload_json='not-json' WHERE job_id=?",
            (poison,),
        )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == valid
    poison_status = repository.status(workspace_id="workspace-1", job_id=poison)
    assert poison_status["state"] == "failed"
    assert poison_status["error_code"] == "malformed_payload"


def test_runner_treats_invalid_job_contract_as_non_retryable(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def invalid(_claim: ClaimedJob) -> None:
        raise ForgeJobInvalidArgumentError("invalid progress")

    registry.register(CODE_MAP_REFRESH_KIND, invalid)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["attempt"] == 1
    assert status["error_code"] == "invalid_job_contract"


def test_runner_treats_job_storage_failure_as_non_retryable(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def storage_invalid(_claim: ClaimedJob) -> None:
        raise ForgeJobStorageError("unsafe store")

    registry.register(CODE_MAP_REFRESH_KIND, storage_invalid)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["attempt"] == 1
    assert status["error_code"] == "job_storage_invalid"


def test_progress_bound_covers_documentation_discovery_limit(tmp_path: Path) -> None:
    from contextunity.forge.jobs.repository import MAX_PROGRESS_ITEMS

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.bind_plan(claim, plan_digest="a" * 64, items_total=4_160)
    repository.update_progress(
        claim,
        items_total=4_160,
        items_completed=4_160,
        items_failed=0,
    )
    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.update_progress(
            claim,
            items_total=MAX_PROGRESS_ITEMS + 1,
            items_completed=0,
            items_failed=0,
        )


def test_runner_converts_unexpected_handler_error_to_retry_state(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def fail(_claim: ClaimedJob) -> None:
        raise RuntimeError("secret detail")

    registry.register(CODE_MAP_REFRESH_KIND, fail)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "handler_failed"


@pytest.mark.asyncio
async def test_runner_cancels_handler_immediately_when_lease_renewal_is_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import runner
    from contextunity.forge.jobs.errors import ForgeJobConflictError

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def blocked(_claim: ClaimedJob) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    def lose_lease(_claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        raise ForgeJobConflictError("lost")

    registry.register(CODE_MAP_REFRESH_KIND, blocked)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(repository, "renew", lose_lease)

    assert await runner.run_forge_job_once(repository, "workspace-1", registry, owner="worker-1")
    assert started.is_set()
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_runner_cancels_handler_when_workspace_identity_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import runner

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()
    started = asyncio.Event()
    cancelled = asyncio.Event()
    active = [True]

    async def blocked(_claim: ClaimedJob) -> None:
        started.set()
        active[0] = False
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    registry.register(CODE_MAP_REFRESH_KIND, blocked)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)

    assert await runner.run_forge_job_once(
        repository,
        "workspace-1",
        registry,
        owner="worker-1",
        active_guard=lambda: active[0],
    )
    assert started.is_set()
    assert cancelled.is_set()
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["error_code"] == "workspace_changed"


@pytest.mark.asyncio
async def test_runner_records_worker_contract_loss_after_claim(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    active = iter((True, False))

    assert await run_forge_job_once(
        repository,
        "workspace-1",
        ForgeJobRegistry(),
        owner="worker-1",
        active_guard=lambda: next(active),
        inactive_error_code="worker_contract_changed",
        inactive_retryable=True,
    )
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "worker_contract_changed"


@pytest.mark.asyncio
async def test_worker_does_not_acquire_lock_when_contract_is_inactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir()
    local_workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=cache,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: local_workspace)
    monkeypatch.setattr(worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", lambda *_args: None)
    monkeypatch.setattr(worker, "register_documentation_jobs", lambda *_args: None)
    monkeypatch.setattr(
        repository,
        "recover_interrupted",
        lambda **_kwargs: pytest.fail("inactive worker must not recover jobs"),
    )
    contract = f"sha256:{'a' * 64}"

    await worker.run_worker(
        once=False,
        poll_seconds=0.1,
        active_guard=lambda: False,
        worker_contract=contract,
    )

    assert not (cache / "forge-jobs-worker.lock").exists()


@pytest.mark.asyncio
async def test_worker_once_skips_artifact_reconciliation_when_contract_is_inactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    monkeypatch.setattr(
        worker,
        "reconcile_terminal_code_map_artifacts",
        lambda *_args: pytest.fail("inactive worker must not reconcile artifacts"),
    )

    assert not await worker.run_worker_once(
        job_repository=repository,
        job_workspace=workspace,
        job_registry=ForgeJobRegistry(),
        job_owner="worker-1",
        active_guard=lambda: False,
    )


@pytest.mark.asyncio
async def test_worker_skips_standby_when_contract_lapses_during_lock_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    class Lock:
        def try_acquire(self) -> bool:
            active[0] = False
            return False

        def release(self) -> None:
            return None

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    active = [True]
    readiness: list[str] = []
    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", lambda *_args, **_kwargs: Lock())
    monkeypatch.setattr(worker, "register_code_map_refresh_job", lambda *_args: None)
    monkeypatch.setattr(worker, "register_documentation_jobs", lambda *_args: None)
    monkeypatch.setattr(
        repository,
        "recover_interrupted",
        lambda **_kwargs: pytest.fail("inactive worker must not recover jobs"),
    )

    await worker.run_worker(
        once=False,
        poll_seconds=0.1,
        active_guard=lambda: active[0],
        readiness=readiness.append,
    )

    assert readiness == []


@pytest.mark.asyncio
async def test_worker_skips_activation_after_contract_lapses_during_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    class Lock:
        def acquire(self) -> None:
            return None

        def release(self) -> None:
            return None

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    active = [True]
    readiness: list[str] = []
    activations: list[str] = []
    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", lambda *_args, **_kwargs: Lock())
    monkeypatch.setattr(worker, "register_code_map_refresh_job", lambda *_args: None)
    monkeypatch.setattr(worker, "register_documentation_jobs", lambda *_args: None)

    def recover_interrupted(**_kwargs: object) -> int:
        active[0] = False
        return 0

    monkeypatch.setattr(repository, "recover_interrupted", recover_interrupted)
    monkeypatch.setattr(
        worker,
        "run_worker_once",
        lambda **_kwargs: pytest.fail("inactive worker must not run jobs"),
    )

    await worker.run_worker(
        once=True,
        poll_seconds=0.1,
        active_guard=lambda: active[0],
        readiness=readiness.append,
        on_active=lambda: activations.append("active"),
    )

    assert activations == []
    assert readiness == []


def test_renewed_lease_prevents_takeover(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.forge.jobs import repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=2.0)
    assert claim is not None
    now[0] = 101.0
    repository.renew(claim, lease_seconds=2.0)
    now[0] = 102.5
    assert repository.claim(workspace_id="workspace-1", owner="worker-2") is None
    repository.complete(claim, result_code="rebuilt")


def test_lock_successor_recovers_interrupted_claim_without_waiting_for_lease(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="crashed-worker")
    assert claim is not None

    assert repository.recover_interrupted(workspace_id="workspace-1") == 1

    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "worker_recovered"
    assert repository.claim(workspace_id="workspace-1", owner="replacement-worker") is not None


def test_terminal_retention_preserves_unexpired_subscription(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage

    monkeypatch.setattr(repository_storage, "MAX_TERMINAL_JOBS", 0)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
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


def test_event_hard_cap_explicitly_expires_lagging_subscription(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage
    from contextunity.forge.jobs.errors import ForgeJobNotFoundError

    monkeypatch.setattr(repository_storage, "MAX_EVENTS", 2)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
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

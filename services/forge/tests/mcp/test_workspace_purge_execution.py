"""Workspace-purge execution, identity, fencing, and receipt tests."""

import asyncio
import json
import sqlite3
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceResult,
    DeleteCellSourceCommand,
)
from contextunity.core.narrowing import as_json_dict, as_str
from support.documentation_jobs import documentation_workspace as _workspace

from contextunity.forge.jobs import workspace_purge, workspace_purge_execution
from contextunity.forge.jobs.contracts import (
    DOCS_RENAME_KIND,
    ClaimedJob,
    WorkspacePurgePlanItem,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.workspace.identity import CommonDirectoryIdentity, LocalWorkspace
from contextunity.forge.workspace.purge_target import revalidate_orphan_target
from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace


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


def _unexpected_revalidation(_target: workspace_purge.AdmittedOrphanWorkspace) -> None:
    pytest.fail("invalid purge target must not be revalidated")


def test_workspace_purge_rejects_orphan_reappearance_at_pre_brain_revalidation(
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
    target = _admitted_purge_target(workspace)
    common = workspace.root.stat()
    current_workspace = LocalWorkspace(
        root=workspace.root,
        workspace_root=workspace.workspace_root,
        cache_dir=workspace.cache_dir,
        workspace_id=workspace.workspace_id,
        common_dir=workspace.root,
        common_dir_identity=CommonDirectoryIdentity(
            path=workspace.root,
            device=common.st_dev,
            inode=common.st_ino,
        ),
        instance_token=workspace.instance_token,
    )
    orphan_record = DiscoveredWorkspace(
        workspace_id=workspace.workspace_id,
        root=Path(target["root"]),
        common_dir=workspace.root,
        instance_token=workspace.instance_token,
        state="orphaned",
        cache_dir=workspace.cache_dir,
    )
    brain_opens = 0
    brain_deletes = 0

    class Brain:
        async def delete_document(self, *, command: DeleteCellSourceCommand) -> CellSourceResult:
            nonlocal brain_deletes
            brain_deletes += 1
            raise AssertionError(f"reappeared orphan reached Brain: {command}")

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        nonlocal brain_opens
        brain_opens += 1
        yield Brain()

    revalidation_count = 0

    def revalidate(target: workspace_purge.AdmittedOrphanWorkspace) -> None:
        nonlocal revalidation_count
        revalidation_count += 1
        if revalidation_count == 3:
            Path(target["root"]).mkdir()
        revalidate_orphan_target(
            target,
            current=current_workspace,
            records=lambda: (orphan_record,),
        )

    def documentation_tenant() -> str:
        return "_doc"

    monkeypatch.setattr(workspace_purge_execution.ingestion, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(
        workspace_purge_execution.ingestion,
        "documentation_tenant",
        documentation_tenant,
    )
    registry = ForgeJobRegistry()
    workspace_purge.register_workspace_purge_job(
        registry,
        repository,
        target=target,
        revalidate_orphan=revalidate,
    )

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    assert revalidation_count == 3
    assert Path(target["root"]).is_dir()
    assert brain_opens == 0
    assert brain_deletes == 0
    status = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "orphan_revalidation_failed"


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
    commands: list[DeleteCellSourceCommand] = []

    class Brain:
        async def delete_document(self, *, command: DeleteCellSourceCommand) -> CellSourceResult:
            commands.append(command)
            return CellSourceResult(
                outcome="deleted",
                state="deleted",
                source_id=source_id,
                revision_id=uuid4(),
                previous_revision_id=revision_id,
                record_count=0,
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        yield Brain()

    def revalidate_orphan(_target: workspace_purge.AdmittedOrphanWorkspace) -> None:
        return None

    def documentation_tenant() -> str:
        return "_doc"

    registry = ForgeJobRegistry()
    workspace_purge.register_workspace_purge_job(
        registry,
        repository,
        target=_admitted_purge_target(workspace),
        revalidate_orphan=revalidate_orphan,
    )
    monkeypatch.setattr(workspace_purge_execution.ingestion, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(
        workspace_purge_execution.ingestion,
        "documentation_tenant",
        documentation_tenant,
    )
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
        decoded: object = json.loads(payload_json)
        mutated = as_json_dict(decoded)
        raw_items = mutated["items"]
        assert isinstance(raw_items, list) and len(raw_items) == 1
        plan_item = as_json_dict(raw_items[0])
        plan_item[field] = str(uuid4())
        if recompute_digest:
            expected_revision_id = plan_item["expected_revision_id"]
            assert expected_revision_id is None or isinstance(expected_revision_id, str)
            items = [
                WorkspacePurgePlanItem(
                    operation_id=as_str(plan_item["operation_id"]),
                    document_key=as_str(plan_item["document_key"]),
                    input_revision=as_str(plan_item["input_revision"]),
                    expected_revision_id=expected_revision_id,
                    source_id=as_str(plan_item["source_id"]),
                    revision_id=as_str(plan_item["revision_id"]),
                )
            ]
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
        async def delete_document(self, *, command: DeleteCellSourceCommand) -> CellSourceResult:
            nonlocal brain_calls
            brain_calls += 1
            raise AssertionError(f"mutated plan reached Brain: {command}")

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        yield Brain()

    def revalidate_orphan(_target: workspace_purge.AdmittedOrphanWorkspace) -> None:
        return None

    monkeypatch.setattr(workspace_purge_execution.ingestion, "open_brain_for_refresh", open_brain)
    with pytest.raises(ForgeJobHandlerError, match="invalid_workspace_purge_job"):
        asyncio.run(
            workspace_purge.execute_workspace_purge(
                claim,
                repository=repository,
                target=_admitted_purge_target(workspace),
                revalidate_orphan=revalidate_orphan,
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
        revalidate_orphan=_unexpected_revalidation,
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
                revalidate_orphan=_unexpected_revalidation,
            )
        )

    assert foreign_cache.stat().st_mode & 0o777 == 0o700
    assert not any(
        (foreign_cache / name).exists()
        for name in ("forge-jobs-worker.lock", "workspace-cache.lock")
    )

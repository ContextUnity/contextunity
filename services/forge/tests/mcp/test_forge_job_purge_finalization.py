from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.types import is_json_dict
from support.forge_job_setup import sqlite_connection
from support.workspace_purge_plan_items import json_plan_items as _json_plan_items
from support.workspace_purge_plan_items import plan_items as _plan_items

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    DocumentLifecycleReceipt,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.repository import ForgeJobRepository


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

    mutated = json.loads(json.dumps(payload))
    assert is_json_dict(mutated)
    items = _plan_items(mutated)
    assert len(items) == 1
    item = items[0]
    item["document_key"] = f"forge:{workspace_id}:docs/mutated.md"
    digest = workspace_purge_inventory_digest(items)
    mutated["items"] = _json_plan_items(items)
    mutated["inventory_digest"] = digest
    with sqlite_connection(cache_dir / "forge-jobs.sqlite3") as connection:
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

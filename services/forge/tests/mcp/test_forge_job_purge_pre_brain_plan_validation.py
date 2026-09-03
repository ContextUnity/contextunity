from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.types import is_json_dict
from support.forge_job_setup import sqlite_connection
from support.workspace_purge_plan_items import json_plan_items as _json_plan_items
from support.workspace_purge_plan_items import plan_items as _plan_items

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.repository import ForgeJobRepository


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
    with sqlite_connection(repository.database) as connection:
        row = connection.execute(
            "SELECT payload_json FROM forge_jobs WHERE job_id=?", (admitted["job_id"],)
        ).fetchone()
        assert row is not None
        payload = json.loads(str(row[0]))
        assert is_json_dict(payload)
        items = _plan_items(payload)
        item = items[0]
        if field == "source_id":
            value = item["source_id"]
            assert isinstance(value, str)
            item["source_id"] = value.upper()
        elif field == "revision_id":
            value = item["revision_id"]
            assert isinstance(value, str)
            item["revision_id"] = value.upper()
        else:
            assert field == "expected_revision_id"
            value = item["expected_revision_id"]
            assert isinstance(value, str)
            item["expected_revision_id"] = value.upper()
        if field == "revision_id":
            item["operation_id"] = workspace_purge_operation_id(
                workspace_id=workspace_id,
                instance_token="instance-1",
                document_key=item["document_key"],
                revision_id=item["revision_id"],
            )
        payload["items"] = _json_plan_items(items)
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

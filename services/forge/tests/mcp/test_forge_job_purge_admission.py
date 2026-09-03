from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND
from contextunity.forge.jobs.errors import ForgeJobCapacityError
from contextunity.forge.jobs.repository import ForgeJobRepository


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

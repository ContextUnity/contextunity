from __future__ import annotations

from pathlib import Path
from typing import Literal
from uuid import uuid4

import pytest
from support.forge_job_setup import enqueue, sqlite_connection

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    WORKSPACE_PURGE_KIND,
    DocumentLifecycleReceipt,
    DocumentLifecycleReceiptInput,
)
from contextunity.forge.jobs.errors import (
    ForgeJobCapacityError,
    ForgeJobConflictError,
    ForgeJobInvalidArgumentError,
)
from contextunity.forge.jobs.repository import ForgeJobRepository


def _receipt_with_noncanonical_effect_id(
    receipt: DocumentLifecycleReceiptInput, field: str
) -> DocumentLifecycleReceiptInput:
    source_id = receipt["source_id"]
    revision_id = receipt["revision_id"]
    expected_revision_id = receipt["expected_revision_id"]
    if field == "source_id":
        assert isinstance(source_id, str)
        source_id = source_id.upper()
    elif field == "revision_id":
        assert isinstance(revision_id, str)
        revision_id = revision_id.upper()
    else:
        assert field == "expected_revision_id"
        assert isinstance(expected_revision_id, str)
        expected_revision_id = expected_revision_id.upper()
    return {
        "operation_id": receipt["operation_id"],
        "document_key": receipt["document_key"],
        "input_revision": receipt["input_revision"],
        "expected_revision_id": expected_revision_id,
        "source_id": source_id,
        "revision_id": revision_id,
        "previous_revision_id": receipt["previous_revision_id"],
        "operation": receipt["operation"],
        "outcome": receipt["outcome"],
        "state": receipt["state"],
    }


def test_document_lifecycle_receipt_is_fenced_append_only_and_replay_exact(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    enqueue(repository, "revision-1")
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
    enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    receipt: DocumentLifecycleReceiptInput = {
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
    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.record_document_lifecycle_receipt(
            claim,
            receipt=_receipt_with_noncanonical_effect_id(receipt, field),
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

    with sqlite_connection(tmp_path / "jobs.sqlite3") as connection:
        row = connection.execute(
            "SELECT plan_digest,items_total FROM forge_jobs WHERE job_id=?", (queued["job_id"],)
        ).fetchone()
    assert row == (digest, 1)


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

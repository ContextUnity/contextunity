"""Focused persistence tests for workspace-purge inventory admission."""

from __future__ import annotations

import sqlite3

import pytest

from contextunity.forge.jobs.contracts import DocumentLifecycleReceipt
from contextunity.forge.jobs.errors import ForgeJobCapacityError


def test_latest_active_receipts_build_the_bounded_purge_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_purge_inventory

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        "CREATE TABLE forge_document_lifecycle_receipts "
        "(workspace_id TEXT, document_key TEXT, receipt_sequence INTEGER, state TEXT)"
    )
    connection.executemany(
        "INSERT INTO forge_document_lifecycle_receipts VALUES (?, ?, ?, ?)",
        [
            ("workspace-1", "forge:workspace-1:docs/a.md", 1, "active"),
            ("workspace-1", "forge:workspace-1:docs/b.md", 2, "active"),
            ("workspace-1", "forge:workspace-1:docs/b.md", 3, "deleted"),
            ("workspace-1", "forge:workspace-1:docs/c.md", 4, "active"),
        ],
    )

    def receipt_from_row(row: sqlite3.Row) -> DocumentLifecycleReceipt:
        return {
            "operation_id": "receipt-operation",
            "workspace_id": "workspace-1",
            "job_id": "receipt-job",
            "document_key": str(row["document_key"]),
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": "receipt-source",
            "revision_id": "receipt-revision",
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
            "receipt_sequence": int(row["receipt_sequence"]),
            "accepted_at": 1.0,
        }

    payload = repository_purge_inventory.build_workspace_purge_payload_from_latest_active_receipts(
        connection,
        workspace="workspace-1",
        instance_token="instance-1",
        receipt_from_row=receipt_from_row,
    )

    items = payload["items"]
    assert isinstance(items, list)
    assert len(items) == 2
    assert isinstance(items[0], dict)
    assert items[0]["document_key"] == "forge:workspace-1:docs/a.md"
    assert isinstance(items[1], dict)
    assert items[1]["document_key"] == "forge:workspace-1:docs/c.md"

    monkeypatch.setattr(repository_purge_inventory, "MAX_PURGE_RECEIPTS", 1)
    with pytest.raises(ForgeJobCapacityError, match="receipt inventory exceeds its bound"):
        repository_purge_inventory.build_workspace_purge_payload_from_latest_active_receipts(
            connection,
            workspace="workspace-1",
            instance_token="instance-1",
            receipt_from_row=receipt_from_row,
        )

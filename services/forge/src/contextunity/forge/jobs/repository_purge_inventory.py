"""Immutable workspace-purge inventory serialization and validation."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from hashlib import sha256
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.types import JsonDict

from .contracts import DocumentLifecycleReceipt, WorkspacePurgePlanItem
from .errors import ForgeJobCapacityError, ForgeJobHandlerError

MAX_PURGE_RECEIPTS = 1_000
_PLAN_ITEM_KEYS = frozenset(
    "operation_id document_key input_revision expected_revision_id source_id revision_id".split()
)
_PLAN_KEYS = frozenset({"instance_token", "inventory_digest", "items", "tombstone"})


def validate_workspace_purge_instance_token(instance_token: object) -> str:
    """Accept the bounded opaque workspace identity, including its NUL separator."""
    if not isinstance(instance_token, str) or not instance_token or len(instance_token) > 256:
        raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
    return instance_token


def is_canonical_uuid(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def workspace_purge_inventory_digest(
    items: Sequence[DocumentLifecycleReceipt | WorkspacePurgePlanItem],
) -> str:
    """Hash every immutable field that can alter a delete effect."""
    values = [
        (
            item["operation_id"],
            item["document_key"],
            item["input_revision"],
            item["expected_revision_id"],
            item["source_id"],
            item["revision_id"],
        )
        for item in items
    ]
    return sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def workspace_purge_tombstone_name(*, workspace_id: str, instance_token: str) -> str:
    return f".{workspace_id}.{sha256(instance_token.encode()).hexdigest()[:24]}.purging"


def workspace_purge_tombstone_name_matches_workspace(
    *, tombstone: str, workspace_id: str, instance_token: object | None = None
) -> bool:
    if instance_token is None:
        return False
    try:
        return tombstone == workspace_purge_tombstone_name(
            workspace_id=workspace_id,
            instance_token=validate_workspace_purge_instance_token(instance_token),
        )
    except ForgeJobHandlerError:
        return False


def workspace_purge_operation_id(
    *, workspace_id: str, instance_token: str, document_key: str, revision_id: str
) -> str:
    """Return the one stable delete identity for an active workspace document revision."""
    return str(
        uuid5(
            NAMESPACE_URL,
            "contextunity/workspace-purge/v1/"
            f"{workspace_id}/{instance_token}/{document_key}/{revision_id}",
        )
    )


def build_workspace_purge_payload_from_latest_active_receipts(
    connection: sqlite3.Connection,
    *,
    workspace: str,
    instance_token: str,
    receipt_from_row: Callable[[sqlite3.Row], DocumentLifecycleReceipt],
) -> JsonDict:
    """Query and serialize the exact bounded active receipt inventory in one transaction."""
    rows = connection.execute(
        "WITH latest AS ("
        "SELECT receipt.*,row_number() OVER ("
        "PARTITION BY document_key ORDER BY receipt_sequence DESC"
        ") AS position FROM forge_document_lifecycle_receipts AS receipt "
        "WHERE workspace_id=?"
        ") SELECT * FROM latest WHERE position=1 AND state='active' "
        "ORDER BY document_key LIMIT ?",
        (workspace, MAX_PURGE_RECEIPTS + 1),
    ).fetchall()
    if len(rows) > MAX_PURGE_RECEIPTS:
        raise ForgeJobCapacityError("Workspace purge receipt inventory exceeds its bound")
    return build_workspace_purge_payload(
        workspace_id=workspace,
        instance_token=instance_token,
        inventory=[receipt_from_row(row) for row in rows],
    )


def build_workspace_purge_payload(
    *,
    workspace_id: str,
    instance_token: str,
    inventory: Sequence[DocumentLifecycleReceipt],
) -> JsonDict:
    """Commit bounded stable delete operations before a worker can call Brain."""
    instance_token = validate_workspace_purge_instance_token(instance_token)
    if len(inventory) > MAX_PURGE_RECEIPTS:
        raise ForgeJobCapacityError("Workspace purge receipt inventory exceeds its bound")
    items: list[WorkspacePurgePlanItem] = [
        {
            "operation_id": workspace_purge_operation_id(
                workspace_id=workspace_id,
                instance_token=instance_token,
                document_key=receipt["document_key"],
                revision_id=receipt["revision_id"],
            ),
            "document_key": receipt["document_key"],
            "input_revision": receipt["input_revision"],
            "expected_revision_id": receipt["expected_revision_id"],
            "source_id": receipt["source_id"],
            "revision_id": receipt["revision_id"],
        }
        for receipt in inventory
    ]
    return cast(
        JsonDict,
        {
            "instance_token": instance_token,
            "inventory_digest": workspace_purge_inventory_digest(items),
            "items": items,
            "tombstone": workspace_purge_tombstone_name(
                workspace_id=workspace_id, instance_token=instance_token
            ),
        },
    )


def validate_workspace_purge_plan(
    payload: JsonDict, *, workspace_id: str, instance_token: str
) -> tuple[str, list[WorkspacePurgePlanItem]]:
    """Reject noncanonical persisted plans before a side effect can begin."""
    instance_token = validate_workspace_purge_instance_token(instance_token)
    digest = payload.get("inventory_digest")
    raw_items = payload.get("items")
    if (
        frozenset(payload) != _PLAN_KEYS
        or payload.get("instance_token") != instance_token
        or not isinstance(digest, str)
        or len(digest) != 64
        or digest.lower() != digest
        or not isinstance(raw_items, list)
        or len(raw_items) > MAX_PURGE_RECEIPTS
        or payload.get("tombstone")
        != workspace_purge_tombstone_name(
            workspace_id=workspace_id, instance_token=instance_token
        )
    ):
        raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
    items: list[WorkspacePurgePlanItem] = []
    for raw in raw_items:
        if not isinstance(raw, dict) or set(raw) != set(_PLAN_ITEM_KEYS):
            raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
        operation_id = raw["operation_id"]
        source_id = raw["source_id"]
        revision_id = raw["revision_id"]
        input_revision = raw["input_revision"]
        document_key = raw["document_key"]
        expected = raw["expected_revision_id"]
        if not (
            isinstance(operation_id, str)
            and isinstance(source_id, str)
            and isinstance(revision_id, str)
            and isinstance(input_revision, str)
            and isinstance(document_key, str)
            and (expected is None or isinstance(expected, str))
        ):
            raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
        if not all(
            is_canonical_uuid(value) for value in (operation_id, source_id, revision_id)
        ) or (
            expected is not None and not is_canonical_uuid(expected)
        ):
            raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
        if len(input_revision) != 64 or input_revision.lower() != input_revision:
            raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
        if operation_id != workspace_purge_operation_id(
            workspace_id=workspace_id,
            instance_token=instance_token,
            document_key=document_key,
            revision_id=revision_id,
        ):
            raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
        items.append(cast(WorkspacePurgePlanItem, raw))
    if workspace_purge_inventory_digest(items) != digest:
        raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
    return digest, items


__all__ = [
    "MAX_PURGE_RECEIPTS",
    "build_workspace_purge_payload_from_latest_active_receipts",
    "build_workspace_purge_payload",
    "is_canonical_uuid",
    "validate_workspace_purge_plan",
    "workspace_purge_inventory_digest",
    "workspace_purge_operation_id",
    "workspace_purge_tombstone_name",
    "workspace_purge_tombstone_name_matches_workspace",
    "validate_workspace_purge_instance_token",
]

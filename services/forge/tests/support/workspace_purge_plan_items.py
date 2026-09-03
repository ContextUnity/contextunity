"""Typed JSON conversion for workspace purge-plan test fixtures."""

from __future__ import annotations

from contextunity.core.types import JsonDict, JsonValue, is_json_dict, is_object_list

from contextunity.forge.jobs.contracts import WorkspacePurgePlanItem


def plan_item(value: object) -> WorkspacePurgePlanItem:
    """Validate one persisted plan item before mutation in a test."""
    assert is_json_dict(value)
    operation_id = value["operation_id"]
    document_key = value["document_key"]
    input_revision = value["input_revision"]
    expected_revision_id = value["expected_revision_id"]
    source_id = value["source_id"]
    revision_id = value["revision_id"]
    assert isinstance(operation_id, str)
    assert isinstance(document_key, str)
    assert isinstance(input_revision, str)
    assert expected_revision_id is None or isinstance(expected_revision_id, str)
    assert isinstance(source_id, str)
    assert isinstance(revision_id, str)
    return {
        "operation_id": operation_id,
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": expected_revision_id,
        "source_id": source_id,
        "revision_id": revision_id,
    }


def plan_items(payload: JsonDict) -> list[WorkspacePurgePlanItem]:
    """Validate all persisted plan items before a test mutates them."""
    raw_items = payload["items"]
    assert is_object_list(raw_items)
    return [plan_item(item) for item in raw_items]


def json_plan_items(items: list[WorkspacePurgePlanItem]) -> list[JsonValue]:
    """Return the JSON representation expected by persisted job payloads."""
    return [
        {
            "operation_id": item["operation_id"],
            "document_key": item["document_key"],
            "input_revision": item["input_revision"],
            "expected_revision_id": item["expected_revision_id"],
            "source_id": item["source_id"],
            "revision_id": item["revision_id"],
        }
        for item in items
    ]

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.cell_source import CellSourceCommand, CellSourceResult
from contextunity.core.types import JsonDict
from pydantic import ValidationError

from contextunity.brain.ingestion.publisher import publish_private_ingestion


class _Brain:
    def __init__(self) -> None:
        self.commands: list[CellSourceCommand] = []

    async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
        self.commands.append(command)
        ordinal = len(self.commands)
        return CellSourceResult(
            outcome="created",
            source_id=UUID(f"00000000-0000-4000-8000-{ordinal:012d}"),
            revision_id=UUID(f"10000000-0000-4000-8000-{ordinal:012d}"),
            previous_revision_id=None,
            state="active",
            record_count=len(command.records),
        )


def _write_shadow(root: Path, kind: str, struct_data: JsonDict) -> None:
    path = root / "shadow" / f"{kind}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "id": f"{kind}:root",
                "input_text": f"{kind} searchable text",
                "struct_data": struct_data,
                "source_type": kind,
            }
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_private_publisher_maps_all_five_kinds_and_reuses_exact_receipts(
    tmp_path: Path,
) -> None:
    _write_shadow(tmp_path, "knowledge", {"filename": "knowledge.md", "description": "Knowledge"})
    _write_shadow(tmp_path, "book", {"book_title": "Book", "chapter": "One", "page_start": 1})
    _write_shadow(tmp_path, "qa", {"session_title": "Session", "question": "Q", "answer": "A"})
    _write_shadow(
        tmp_path,
        "video",
        {"video_id": "video-1", "video_name": "Video", "timestamp_seconds": 1},
    )
    _write_shadow(
        tmp_path,
        "web",
        {"crawl_seed_url": "https://example.test", "url": "https://example.test/page"},
    )
    brain = _Brain()

    first = await publish_private_ingestion(
        assets_root=tmp_path,
        brain=brain,
        tenant_id="tenant-a",
        scope_path="private.ingestion",
    )

    assert len(first) == 5
    assert [command.normalization_profile.profile_id for command in brain.commands] == [
        "book",
        "knowledge",
        "qa",
        "video",
        "web",
    ]
    first_commands = tuple(brain.commands)
    await publish_private_ingestion(
        assets_root=tmp_path,
        brain=brain,
        tenant_id="tenant-a",
        scope_path="private.ingestion",
    )
    for first_command, replay_command in zip(first_commands, brain.commands[5:], strict=True):
        assert replay_command.operation_id == first_command.operation_id
        assert replay_command.expected_revision_id is None
        assert replay_command.model_dump(mode="json") == first_command.model_dump(mode="json")


@pytest.mark.asyncio
async def test_private_publisher_rejects_any_malformed_group_before_first_sdk_call(
    tmp_path: Path,
) -> None:
    _write_shadow(tmp_path, "knowledge", {"filename": "knowledge.md"})
    _write_shadow(tmp_path, "web", {"url": "https://example.test/page"})
    brain = _Brain()

    with pytest.raises(ValueError, match="crawl_seed_url"):
        await publish_private_ingestion(
            assets_root=tmp_path,
            brain=brain,
            tenant_id="tenant-a",
        )

    assert brain.commands == []


@pytest.mark.asyncio
async def test_private_publisher_rejects_unknown_struct_fields_without_publishing(
    tmp_path: Path,
) -> None:
    _write_shadow(
        tmp_path,
        "knowledge",
        {"filename": "knowledge.md", "unknown_field": "rejected"},
    )
    brain = _Brain()

    with pytest.raises(ValidationError, match="unknown_field"):
        await publish_private_ingestion(
            assets_root=tmp_path,
            brain=brain,
            tenant_id="tenant-a",
        )

    assert brain.commands == []
    assert not (tmp_path / "output").exists()


@pytest.mark.asyncio
async def test_private_publisher_binds_expected_revision_only_for_material_manifest_change(
    tmp_path: Path,
) -> None:
    _write_shadow(tmp_path, "knowledge", {"filename": "knowledge.md", "description": "Knowledge"})
    brain = _Brain()
    [first] = await publish_private_ingestion(
        assets_root=tmp_path,
        brain=brain,
        tenant_id="tenant-a",
        user_id="user-a",
        scope_path="private.ingestion",
    )
    _write_shadow(
        tmp_path,
        "knowledge",
        {"filename": "knowledge.md", "description": "Revised knowledge"},
    )
    await publish_private_ingestion(
        assets_root=tmp_path,
        brain=brain,
        tenant_id="tenant-a",
        user_id="user-a",
        scope_path="private.ingestion",
    )
    first_command, replacement = brain.commands
    assert first_command.expected_revision_id is None
    assert first_command.visibility == "user"
    assert first_command.subject.user_id == "user-a"
    assert replacement.operation_id != first_command.operation_id
    assert replacement.expected_revision_id == first.revision_id
    assert replacement.visibility == "user"

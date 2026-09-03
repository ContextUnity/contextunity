from __future__ import annotations

import json
import shutil
from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.ingestion.publisher import publish_private_ingestion
from contextunity.brain.storage.sqlite.store import SqliteBrainStore
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.types import is_json_dict

from services.brain.tests.integration.knowledge_handlers_lifecycle_support import (
    LifecycleInventory,
    SourceHead,
    SourceRevision,
    read_lifecycle_inventory,
    read_source_lifecycle,
)

from .test_knowledge_handlers_inproc import client, configuration, server, service

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def brain_config() -> Generator[BrainConfig, None, None]:
    active_config = configuration()
    set_core_config(active_config)
    try:
        yield active_config
    finally:
        reset_core_config()


def _write_artifact(root: Path, *, content: str, description: str = "Knowledge") -> None:
    shadow = root / "shadow" / "knowledge.jsonl"
    shadow.parent.mkdir(parents=True, exist_ok=True)
    shadow.write_text(
        json.dumps(
            {
                "id": "knowledge:root",
                "input_text": content,
                "struct_data": {"filename": "knowledge.md", "description": description},
                "source_type": "knowledge",
            }
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_private_ingestion_identical_replay_preserves_all_durable_rows(
    tmp_path: Path,
    brain_config: BrainConfig,
) -> None:
    _write_artifact(tmp_path, content="private ingestion production marker")
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))

    async with server(service(store), brain_config) as host:
        async with client(host, Permissions.BRAIN_WRITE) as brain:
            [first] = await publish_private_ingestion(
                assets_root=tmp_path,
                brain=brain,
                tenant_id="tenant-a",
                scope_path="private.ingestion",
            )
            before_replay = read_lifecycle_inventory(store, tenant_id="tenant-a")
            [replay] = await publish_private_ingestion(
                assets_root=tmp_path,
                brain=brain,
                tenant_id="tenant-a",
                scope_path="private.ingestion",
            )

    assert first.outcome == "created"
    assert replay.outcome == "created"
    assert replay.replayed is True
    assert replay.source_id == first.source_id
    assert replay.revision_id == first.revision_id
    assert before_replay == LifecycleInventory(1, 1, 1, 1, 1)
    assert read_lifecycle_inventory(store, tenant_id="tenant-a") == before_replay
    lifecycle = read_source_lifecycle(store, source_id=str(first.source_id), revision_id=str(first.revision_id))
    assert lifecycle.head == SourceHead("active", str(first.revision_id), 1)
    assert lifecycle.revision == SourceRevision("ingest", "created", "active", 1, None)
    [cell] = await store.query_cells(tenant_id="tenant-a", scope_path="private.ingestion")
    assert cell["content"] == "private ingestion production marker"
    metadata = cell["metadata"]
    assert is_json_dict(metadata)
    assert metadata["ingestion_kind"] == "knowledge"


@pytest.mark.asyncio
async def test_private_ingestion_material_replay_transitions_one_parent_linked_head(
    tmp_path: Path,
    brain_config: BrainConfig,
) -> None:
    _write_artifact(tmp_path, content="private ingestion original marker")
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    async with server(service(store), brain_config) as host:
        async with client(host, Permissions.BRAIN_WRITE) as brain:
            [first] = await publish_private_ingestion(
                assets_root=tmp_path,
                brain=brain,
                tenant_id="tenant-a",
                scope_path="private.ingestion",
            )
            _write_artifact(tmp_path, content="private ingestion revised marker", description="Revised")
            [replaced] = await publish_private_ingestion(
                assets_root=tmp_path,
                brain=brain,
                tenant_id="tenant-a",
                scope_path="private.ingestion",
            )

    assert replaced.outcome == "replaced"
    assert replaced.replayed is False
    assert replaced.source_id == first.source_id
    assert replaced.revision_id != first.revision_id
    assert replaced.previous_revision_id == first.revision_id
    lifecycle = read_source_lifecycle(store, source_id=str(replaced.source_id), revision_id=str(replaced.revision_id))
    assert lifecycle.head == SourceHead("active", str(replaced.revision_id), 2)
    assert lifecycle.revision == SourceRevision("ingest", "replaced", "active", 1, str(first.revision_id))
    assert (
        lifecycle.source_count,
        lifecycle.revision_count,
        lifecycle.manifest_count,
        lifecycle.cell_count,
    ) == (1, 2, 2, 2)
    [cell] = await store.query_cells(tenant_id="tenant-a", scope_path="private.ingestion")
    assert cell["content"] == "private ingestion revised marker"


@pytest.mark.asyncio
async def test_private_ingestion_stale_publisher_conflict_leaves_loser_without_writes(
    tmp_path: Path,
    brain_config: BrainConfig,
) -> None:
    publisher_a = tmp_path / "publisher-a"
    _write_artifact(publisher_a, content="private ingestion original marker")
    publisher_b = tmp_path / "publisher-b"
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    async with server(service(store), brain_config) as host:
        async with client(host, Permissions.BRAIN_WRITE) as first_brain:
            [created] = await publish_private_ingestion(
                assets_root=publisher_a,
                brain=first_brain,
                tenant_id="tenant-a",
                scope_path="private.ingestion",
            )
        shutil.copytree(publisher_a, publisher_b)
        _write_artifact(publisher_a, content="publisher a replacement")
        _write_artifact(publisher_b, content="publisher b replacement")
        async with client(host, Permissions.BRAIN_WRITE) as winning_brain:
            [winner] = await publish_private_ingestion(
                assets_root=publisher_a,
                brain=winning_brain,
                tenant_id="tenant-a",
                scope_path="private.ingestion",
            )
        before_loser = read_lifecycle_inventory(store, tenant_id="tenant-a")
        async with client(host, Permissions.BRAIN_WRITE) as losing_brain:
            with pytest.raises(PlatformServiceError, match="BRAIN_STALE_SOURCE_REVISION"):
                await publish_private_ingestion(
                    assets_root=publisher_b,
                    brain=losing_brain,
                    tenant_id="tenant-a",
                    scope_path="private.ingestion",
                )

    assert winner.previous_revision_id == created.revision_id
    assert before_loser == LifecycleInventory(1, 1, 2, 2, 2)
    assert read_lifecycle_inventory(store, tenant_id="tenant-a") == before_loser
    [cell] = await store.query_cells(tenant_id="tenant-a", scope_path="private.ingestion")
    assert cell["content"] == "publisher a replacement"


@pytest.mark.asyncio
async def test_private_ingestion_malformed_artifact_preserves_durable_state(
    tmp_path: Path,
    brain_config: BrainConfig,
) -> None:
    _write_artifact(tmp_path, content="valid record must not publish before malformed input")
    shadow = tmp_path / "shadow" / "knowledge.jsonl"
    with shadow.open("a", encoding="utf-8") as artifact:
        artifact.write(
            json.dumps(
                {
                    "id": "knowledge:malformed",
                    "input_text": "missing struct_data",
                    "source_type": "knowledge",
                }
            )
            + "\n"
        )
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))

    async with server(service(store), brain_config) as host:
        async with client(host, Permissions.BRAIN_WRITE) as brain:
            before_malformed = read_lifecycle_inventory(store, tenant_id="tenant-a")
            with pytest.raises(ValueError, match="requires struct_data"):
                await publish_private_ingestion(
                    assets_root=tmp_path,
                    brain=brain,
                    tenant_id="tenant-a",
                    scope_path="private.ingestion",
                )

    assert before_malformed == LifecycleInventory(0, 0, 0, 0, 0)
    assert read_lifecycle_inventory(store, tenant_id="tenant-a") == before_malformed
    assert await store.query_cells(tenant_id="tenant-a", scope_path="private.ingestion") == []

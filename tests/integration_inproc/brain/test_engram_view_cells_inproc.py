"""Real gRPC proof for bounded Engram View cell expansion and stale-cache rejection."""

from __future__ import annotations

from collections.abc import Generator
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramViewConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.engram_view import EngramViewIndex, GetEngramViewCellsRequest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, json_dict_list_as_json
from contextunity.core.parsing import json_dumps
from contextunity.core.permissions import Permissions

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell_id
from tests.integration.brain.engram_test_support import (
    brain_client,
    brain_server,
    brain_service,
    engram_verified_subject,
)
from tests.integration.brain.engram_test_support import engram_config as make_engram_config

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _obsolete_section_digest(view: EngramViewIndex) -> str:
    """Return the legacy aggregate receipt with only one persisted codec changed."""
    payload = as_json_dict(view.model_dump(mode="json", exclude={"content_hash"}))
    sections = as_json_dict_list(payload.get("sections"))
    if not sections:
        raise AssertionError("View fixture must contain one JSON section")
    obsolete = dict(sections[0])
    obsolete["codec"] = "toon"
    payload["sections"] = json_dict_list_as_json([obsolete, *sections[1:]])
    serialized = json_dumps(payload, sort_keys=True, ensure_ascii=False)
    return sha256(serialized.encode()).hexdigest()


@pytest.fixture
def engram_view_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    config.engram_view = EngramViewConfig(enabled=True)
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_view_cells_reject_undeclared_source_ids_without_a_partial_response(
    tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    """A View index never upgrades an arbitrary requested id into a source read."""
    store = SqliteBrainStore(db_path=str(tmp_path / "view-cells.sqlite3"), vector_dim=8)
    service = brain_service(store)
    curated = await service.engram_curator.curate_engram_candidate(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(await source_cell_id(store)),
    )
    request = GetEngramViewCellsRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
        cell_ids=(uuid4(),),
    )
    async with brain_server(service, engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError, match="Engram View cell source not found"):
                await client.get_engram_view_cells(request)


@pytest.mark.asyncio
async def test_view_cells_reject_obsolete_private_cache_without_writing_canonical_data(
    tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    """A legacy derived section is unavailable and a read leaves canonical rows unchanged."""
    store = SqliteBrainStore(db_path=str(tmp_path / "invalid-view-cells.sqlite3"), vector_dim=8)
    service = brain_service(store)
    source_id = await source_cell_id(store)
    command = engram_command(source_id)
    curated = await service.engram_curator.curate_engram_candidate(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=command,
    )
    view = await store.get_engram_view(
        tenant_id=TENANT_ID,
        parent=curated,
        engram_id=str(curated.engram_id),
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
    )
    assert view is not None
    obsolete_digest = _obsolete_section_digest(view)
    with store.get_sqlite_connection() as db:
        canonical_before = db.execute(
            "SELECT source_hash, content_hash FROM engram_revisions WHERE tenant_id = ? AND engram_id = ? AND revision = ?",
            (TENANT_ID, str(curated.engram_id), curated.revision),
        ).fetchone()
        db.execute(
            "UPDATE engram_view_indexes SET content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
            (obsolete_digest, TENANT_ID, str(curated.engram_id)),
        )
        db.execute(
            "UPDATE engram_view_sections SET codec = 'toon' WHERE tenant_id = ? AND engram_id = ?",
            (TENANT_ID, str(curated.engram_id)),
        )
    request = GetEngramViewCellsRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
        cell_ids=(uuid4(),),
    )
    async with brain_server(service, engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError, match="Engram View not found"):
                await client.get_engram_view_cells(request)
    with store.get_sqlite_connection() as db:
        assert (
            db.execute(
                "SELECT source_hash, content_hash FROM engram_revisions WHERE tenant_id = ? AND engram_id = ? AND revision = ?",
                (TENANT_ID, str(curated.engram_id), curated.revision),
            ).fetchone()
            == canonical_before
        )
        assert (
            db.execute(
                "SELECT codec FROM engram_view_sections WHERE tenant_id = ? AND engram_id = ?",
                (TENANT_ID, str(curated.engram_id)),
            ).fetchone()["codec"]
            == "toon"
        )
    rebuilt = await service.engram_curator.curate_engram_candidate(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=command,
    )
    assert rebuilt.engram_id == curated.engram_id
    with store.get_sqlite_connection() as db:
        assert (
            db.execute(
                "SELECT codec FROM engram_view_sections WHERE tenant_id = ? AND engram_id = ?",
                (TENANT_ID, str(curated.engram_id)),
            ).fetchone()["codec"]
            == "json"
        )

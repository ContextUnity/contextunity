"""Real gRPC proof for bounded, ordered Engram View cell expansion."""

from __future__ import annotations

from collections.abc import Generator
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramViewConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.engram_view import (
    EngramViewIndex,
    EngramViewLine,
    EngramViewPromptCacheMetadata,
    GetEngramViewCellsRequest,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.toon import (
    EncodedSection,
    StructuredBrainCellRow,
    StructuredSection,
    encode_engram_evidence_section,
)

from tests.integration.brain.engram_test_support import (
    TENANT_ID,
    USER_ID,
    brain_client,
    brain_server,
    brain_service,
    engram_command,
    engram_verified_subject,
    source_cell_id,
)
from tests.integration.brain.engram_test_support import (
    engram_config as make_engram_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def engram_view_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    config.engram_view = EngramViewConfig(enabled=True, structured_codec_enabled=True, codec="toon")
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
async def test_view_cells_rejects_malformed_toon_without_a_partial_response(
    tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    """A corrupt persisted section fails closed at the public gRPC endpoint."""
    store = SqliteBrainStore(db_path=str(tmp_path / "invalid-view-cells.sqlite3"), vector_dim=8)
    curated = await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(await source_cell_id(store)),
    )
    payload = "TOON/0\n"
    malformed = EncodedSection(
        codec="toon",
        payload=payload,
        content_hash=sha256(payload.encode()).hexdigest(),
        token_count=1,
        source_rows=1,
    )
    cell_ids = tuple(UUID(int=index + 1) for index in range(128))
    valid = encode_engram_evidence_section(
        StructuredSection(
            rows=tuple(
                StructuredBrainCellRow(cell_id=cell_id, content_hash=f"{index:064x}")
                for index, cell_id in enumerate(cell_ids)
            )
        )
    )
    view = EngramViewIndex(
        engram_id=curated.engram_id,
        revision=curated.revision,
        source_hash=curated.source_hash,
        parent_content_hash=curated.content_hash,
        content_hash="d" * 64,
        prompt_cache_metadata=EngramViewPromptCacheMetadata.from_parent(curated),
        lines=(EngramViewLine(line_id="summary", text="View"),),
        sections=(valid, malformed),
        references=(),
        token_estimate=1,
        token_reduction_percent=0,
        codec_decision="toon",
        status="generated",
        pin_state="pin_set",
    )
    await store.put_engram_view(
        tenant_id=TENANT_ID,
        parent=curated,
        view=view.model_copy(update={"content_hash": view.canonical_digest()}),
    )
    request = GetEngramViewCellsRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
        cell_ids=cell_ids,
    )

    async with brain_server(brain_service(store), engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError, match="Engram View not found"):
                await client.get_engram_view_cells(request)

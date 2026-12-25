"""Real Brain gRPC proposal contracts through the public SDK."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramsConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)
from contextunity.core.engrams import (
    EngramEvidenceUuidRef,
    EngramKind,
    EngramQuery,
    ProposeEngramInput,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope

from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    USER_ID,
    advance_source_cell,
    delete_source_cell,
    source_cell,
    source_cell_id,
)
from tests.integration.brain.engram_test_support import (
    brain_client,
    brain_server,
    brain_service,
    engram_verified_subject,
)
from tests.integration.brain.engram_test_support import (
    engram_config as make_engram_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def engram_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _proposal(
    cell_id: UUID, *, operation_id: UUID | None = None, markdown: str = "# review draft"
) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def _engram_counts(store: SqliteBrainStore, *, tenant_id: str) -> tuple[int, int, int, int, int, int, int]:
    """Read tenant-scoped physical counts for every Engram aggregate table."""
    with store.get_sqlite_connection() as db:
        counts = tuple(
            int(db.execute(f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?", (tenant_id,)).fetchone()[0])
            for table in (
                "engrams",
                "engram_transitions",
                "engram_revisions",
                "engram_links",
                "engram_evidence",
                "engram_dependencies",
                "engram_replays",
            )
        )
    assert len(counts) == 7
    return counts[0], counts[1], counts[2], counts[3], counts[4], counts[5], counts[6]


@pytest.mark.asyncio
async def test_propose_sdk_creates_noninjectable_draft_and_replays(tmp_path: Path, engram_config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    proposal = _proposal(cell_id)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(
            host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
        ) as client:
            created = await client.propose_engram(proposal)
            replayed = await client.propose_engram(proposal)
            fetched = await client.get_engram(engram_id=str(created.engram_id), scope=created.provenance.scope)
            queried = [record async for record in client.query_engrams(EngramQuery())]
            with pytest.raises(PlatformServiceError, match="different request"):
                await client.propose_engram(
                    _proposal(cell_id, operation_id=proposal.operation_id, markdown="# changed")
                )

    assert replayed == created
    assert created.materialization_state == "draft"
    assert created.governance_state == "review_required"
    assert created.eligibility.eligible is False
    assert created.eligibility.reason == "review_required"
    assert fetched is None
    assert queried == []


@pytest.mark.asyncio
async def test_propose_sdk_gate_and_admin_denials_do_not_write(tmp_path: Path, engram_config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-denial.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    gate_operation_id = uuid4()
    admin_operation_id = uuid4()
    engram_config.engrams = EngramsConfig(enabled=False)
    set_core_config(engram_config)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
            with pytest.raises(PlatformServiceError, match="disabled by operator policy"):
                await client.propose_engram(_proposal(cell_id, operation_id=gate_operation_id))
    engram_config.engrams = EngramsConfig(enabled=True)
    set_core_config(engram_config)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.propose_engram(_proposal(cell_id, operation_id=admin_operation_id))
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
            gate_retry = await client.propose_engram(
                _proposal(cell_id, operation_id=gate_operation_id, markdown="# gate retry")
            )
            admin_retry = await client.propose_engram(
                _proposal(cell_id, operation_id=admin_operation_id, markdown="# admin retry")
            )

    assert gate_retry.markdown == "# gate retry"
    assert admin_retry.markdown == "# admin retry"
    assert (
        await store.query_engrams(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            query=EngramQuery(),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_resolve_engrams_requires_brain_read_at_real_grpc_boundary(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    """Admit only the signed, tenant-bound Brain read authority to the resolver."""
    store = SqliteBrainStore(db_path=str(tmp_path / "resolution-permission.sqlite3"), vector_dim=8)
    request = ResolveEngramsByEvidenceRefsRequest(
        evidence_refs=(BrainCellResolutionRef(id=uuid4()),),
        scope=SearchScope(mode="tenant"),
        limit=1,
    )

    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.ROUTER_EXECUTE) as missing_read_client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await missing_read_client.resolve_engrams_by_evidence_refs(request)
        async with brain_client(host, Permissions.BRAIN_READ) as reader_client:
            resolved = await reader_client.resolve_engrams_by_evidence_refs(request)

    assert resolved == ResolveEngramsByEvidenceRefsResult()


@pytest.mark.asyncio
async def test_propose_sdk_rejects_foreign_private_evidence_before_mutation(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-user-denial.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)

    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, user_id="other-user") as client:
            with pytest.raises(PlatformServiceError, match="not visible"):
                await client.propose_engram(_proposal(cell_id))

    assert _engram_counts(store, tenant_id=TENANT_ID) == (0, 0, 0, 0, 0, 0, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("source_mutation", ["advance", "delete"])
async def test_propose_sdk_rejects_stale_source_replay_without_markdown_or_mutation(
    tmp_path: Path, engram_config: BrainConfig, source_mutation: str
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / f"proposal-source-{source_mutation}.sqlite3"), vector_dim=8)
    source = await source_cell(store)
    proposal = _proposal(source.cell_id)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(
            host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
        ) as client:
            await client.propose_engram(proposal)
            if source_mutation == "advance":
                await advance_source_cell(store, source)
            else:
                await delete_source_cell(store, source)
            before_replay = _engram_counts(store, tenant_id=TENANT_ID)
            with pytest.raises(PlatformServiceError, match="current through its source manifest") as denied:
                await client.propose_engram(proposal)
            assert proposal.markdown not in str(denied.value)
            assert _engram_counts(store, tenant_id=TENANT_ID) == before_replay
            with pytest.raises(PlatformServiceError, match="current through its source manifest") as fresh_denied:
                await client.propose_engram(proposal.model_copy(update={"operation_id": uuid4()}))
            assert proposal.markdown not in str(fresh_denied.value)
            assert _engram_counts(store, tenant_id=TENANT_ID) == before_replay

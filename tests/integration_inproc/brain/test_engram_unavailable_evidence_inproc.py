"""Real Brain gRPC proof for unavailable Engram evidence owners."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.engrams import EngramCommand, EngramKind, ProposeEngramInput
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions

from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    UNAVAILABLE_EVIDENCE_KINDS,
    UnavailableEvidenceKind,
    source_cell_id,
    unavailable_evidence,
)
from tests.integration.brain.engram_test_support import brain_client, brain_server, brain_service

pytestmark = [pytest.mark.integration, pytest.mark.inproc]
Operation = Literal["command", "proposal"]


@pytest.fixture
def engram_config() -> Generator[BrainConfig, None, None]:
    from tests.integration.brain.engram_test_support import engram_config as make_engram_config

    config = make_engram_config()
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _command(cell_id: UUID, *, kind: UnavailableEvidenceKind) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="SECRET unavailable-evidence inproc command",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(unavailable_evidence(kind),),
        submitted_confidence=0.8,
    )


def _proposal(cell_id: UUID, *, kind: UnavailableEvidenceKind) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="SECRET unavailable-evidence inproc proposal",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(unavailable_evidence(kind),),
        submitted_confidence=0.8,
    )


def _counts(store: SqliteBrainStore, *, tenant_id: str) -> tuple[int, ...]:
    tables = (
        "engrams",
        "engram_revisions",
        "engram_links",
        "engram_evidence",
        "engram_dependencies",
        "engram_replays",
        "engram_transitions",
    )
    with store.get_sqlite_connection() as db:
        return tuple(
            int(db.execute(f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?", (tenant_id,)).fetchone()[0])
            for table in tables
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "evidence_kind"),
    [(operation, kind) for operation in ("command", "proposal") for kind in UNAVAILABLE_EVIDENCE_KINDS],
)
async def test_unavailable_evidence_rejects_over_real_grpc_without_mutation(
    tmp_path: Path,
    engram_config: BrainConfig,
    operation: Operation,
    evidence_kind: UnavailableEvidenceKind,
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"inproc-{operation}-{evidence_kind}.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    before = _counts(store, tenant_id=TENANT_ID)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(
            host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
        ) as client:
            with pytest.raises(PlatformServiceError) as error:
                if operation == "command":
                    await client.curate_engram(_command(cell_id, kind=evidence_kind))
                else:
                    await client.propose_engram(_proposal(cell_id, kind=evidence_kind))

    assert "SECRET unavailable-evidence" not in str(error.value)
    assert _counts(store, tenant_id=TENANT_ID) == before

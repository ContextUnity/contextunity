"""SQLite fail-closed proof for Engram evidence owners without currentness."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import (
    EngramCommand,
    EngramKind,
    ProposeEngramInput,
)
from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    UNAVAILABLE_EVIDENCE_KINDS,
    USER_ID,
    UnavailableEvidenceKind,
    source_cell_id,
    unavailable_evidence,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore

Operation = Literal["command", "proposal"]


def _command(cell_id: UUID, *, kind: UnavailableEvidenceKind) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="SECRET unavailable-evidence command content",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(unavailable_evidence(kind),),
        submitted_confidence=0.8,
    )


def _proposal(cell_id: UUID, *, kind: UnavailableEvidenceKind) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="SECRET unavailable-evidence proposal content",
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
        counts = tuple(
            int(
                db.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?", (tenant_id,)
                ).fetchone()[0]
            )
            for table in tables
        )
    return counts


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "evidence_kind"),
    [
        (operation, kind)
        for operation in ("command", "proposal")
        for kind in UNAVAILABLE_EVIDENCE_KINDS
    ],
)
async def test_unavailable_evidence_rejects_command_and_proposal_without_sqlite_mutation(
    tmp_path: Path,
    operation: Operation,
    evidence_kind: UnavailableEvidenceKind,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    store = SqliteBrainStore(
        str(tmp_path / f"unavailable-{operation}-{evidence_kind}.sqlite3"), vector_dim=8
    )
    cell_id = await source_cell_id(store)
    before = _counts(store, tenant_id=TENANT_ID)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")
    with pytest.raises(BrainValidationError) as error:
        if operation == "command":
            await store.curate_engram(
                subject=subject,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                command=_command(cell_id, kind=evidence_kind),
            )
        else:
            await store.propose_engram(
                subject=subject,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                proposal=_proposal(cell_id, kind=evidence_kind),
            )

    assert "SECRET unavailable-evidence" not in str(error.value)
    assert _counts(store, tenant_id=TENANT_ID) == before

"""SQLite source-owner redaction contracts for Engram dependencies."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    ProposeEngramInput,
)
from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore

RedactionStatus = Literal["not_redacted", "redacted"]


def _source_command(*, source_key: str, redaction_status: RedactionStatus) -> CellSourceCommand:
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=TENANT_ID),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key=source_key,
            source_uri=f"source://{source_key}",
            kind="knowledge",
        ),
        scope_path="tenant_a.engrams",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="source:1",
                search_text="SECRET redacted source bytes",
                title="redacted.md",
                payload={"filename": "redacted.md"},
            ),
        ),
    )
    payload: dict[str, object] = command.model_dump(mode="python")
    payload["redaction_status"] = redaction_status
    return CellSourceCommand.model_validate(payload)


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
            int(
                db.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?", (tenant_id,)
                ).fetchone()[0]
            )
            for table in tables
        )


def _cell_id(store: SqliteBrainStore, *, source_id: UUID) -> UUID:
    with store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?",
            (TENANT_ID, str(source_id)),
        ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


@pytest.mark.asyncio
async def test_owner_redaction_status_persists_immutably_and_blocks_engram_boundaries(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    store = SqliteBrainStore(str(tmp_path / "redaction.sqlite3"), vector_dim=8)
    command = _source_command(source_key="redacted-source", redaction_status="redacted")
    applied = await store.apply_cell_source_command(command=command, producer_source_type="manual")

    with store.get_sqlite_connection() as db:
        row = db.execute(
            """
            SELECT sources.redaction_status, revisions.redaction_status
            FROM cell_sources AS sources
            JOIN cell_source_revisions AS revisions
              ON revisions.tenant_id = sources.tenant_id
             AND revisions.source_id = sources.source_id
             AND revisions.revision_id = sources.current_revision_id
            WHERE sources.tenant_id = ? AND sources.source_id = ?
            """,
            (TENANT_ID, str(applied.source_id)),
        ).fetchone()
    assert row is not None and row[0] == "redacted" and row[1] == "redacted"
    snapshot = await store.read_immutable_source_revision(
        tenant_id=TENANT_ID,
        source_id=applied.source_id,
        source_revision_id=applied.revision_id,
    )
    snapshot_payload = snapshot.model_dump(mode="json")
    assert snapshot_payload["redaction_status"] == "redacted"
    assert "SECRET redacted source bytes" not in str(snapshot_payload)
    cell_id = _cell_id(store, source_id=applied.source_id)
    before = _counts(store, tenant_id=TENANT_ID)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")

    for operation in ("curate", "propose"):
        with pytest.raises(BrainValidationError) as error:
            if operation == "curate":
                await store.curate_engram(
                    subject=subject,
                    tenant_id=TENANT_ID,
                    user_id=USER_ID,
                    project_id="platform",
                    command=EngramCommand(
                        operation_id=uuid4(),
                        markdown="SECRET redacted Engram content",
                        kind=EngramKind.RUNBOOK,
                        linked_cell_ids=(cell_id,),
                        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
                        submitted_confidence=0.8,
                    ),
                )
            else:
                await store.propose_engram(
                    subject=subject,
                    tenant_id=TENANT_ID,
                    user_id=USER_ID,
                    project_id="platform",
                    proposal=ProposeEngramInput(
                        operation_id=uuid4(),
                        markdown="SECRET redacted proposal content",
                        kind=EngramKind.RUNBOOK,
                        linked_cell_ids=(cell_id,),
                        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
                        submitted_confidence=0.8,
                    ),
                )
        assert "SECRET redacted" not in str(error.value)
        assert _counts(store, tenant_id=TENANT_ID) == before

    try:
        with store.get_sqlite_connection() as db:
            db.execute(
                "UPDATE cell_source_revisions SET redaction_status = 'not_redacted' "
                "WHERE tenant_id = ? AND source_id = ? AND revision_id = ?",
                (TENANT_ID, str(applied.source_id), str(applied.revision_id)),
            )
            db.commit()
    except sqlite3.Error:
        unchanged_snapshot = await store.read_immutable_source_revision(
            tenant_id=TENANT_ID,
            source_id=applied.source_id,
            source_revision_id=applied.revision_id,
        )
        unchanged_payload = unchanged_snapshot.model_dump(mode="json")
        assert unchanged_payload["redaction_status"] == "redacted"
        assert "SECRET redacted source bytes" not in str(unchanged_payload)
    else:
        with pytest.raises(BrainValidationError) as read_error:
            await store.read_immutable_source_revision(
                tenant_id=TENANT_ID,
                source_id=applied.source_id,
                source_revision_id=applied.revision_id,
            )
        assert "SECRET redacted source bytes" not in str(read_error.value)
    assert _counts(store, tenant_id=TENANT_ID) == before

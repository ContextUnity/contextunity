"""SQLite proof that Curator applies its target scope before any Engram write."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind
from contextunity.core.parsing import json_dumps
from contextunity.core.search_cells import SearchScope, terminal_project_scope_path
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, source_cell

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _command(cell_id: UUID, *, target_scope: SearchScope) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# scope ceiling",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
        target_scope=target_scope,
    )


def _engram_write_counts(store: SqliteBrainStore) -> tuple[int, ...]:
    tables = (
        "engrams",
        "engram_revisions",
        "engram_links",
        "engram_evidence",
        "engram_dependencies",
        "engram_replays",
        "engram_operations",
    )
    with store.get_sqlite_connection() as db:
        return tuple(
            int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) for table in tables
        )


def _curator(store: SqliteBrainStore) -> EngramCurator:
    return EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
    )


def _legacy_terminal_owner(
    db: sqlite3.Connection, *, kind: Literal["execution_trace", "brain_synapse"]
) -> EngramEvidenceUuidRef:
    """Seed a pre-v8 terminal owner that cannot support narrowed curation."""
    trace_id, graph_run_id = uuid4(), uuid4()
    db.execute(
        "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, "
        "payload_digest, terminal_status, metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(trace_id),
            TENANT_ID,
            "scope-test-agent",
            USER_ID,
            str(graph_run_id),
            "a" * 64,
            "succeeded",
            json_dumps({"project_id": "project-a"}),
            json_dumps({"outcome": "succeeded"}),
        ),
    )
    if kind == "execution_trace":
        return EngramEvidenceUuidRef(kind=kind, id=trace_id)
    synapse_id = uuid4()
    db.execute(
        "INSERT INTO synapses (id, tenant_id, agent_id, graph_run_id, action_type, action_data, "
        "status, scope_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(synapse_id),
            TENANT_ID,
            "scope-test-agent",
            str(graph_run_id),
            "test",
            json_dumps({"kind": "safe"}),
            "confirmed",
            "memory.private",
        ),
    )
    return EngramEvidenceUuidRef(kind=kind, id=synapse_id)


@pytest.mark.asyncio
async def test_curator_rejects_out_of_scope_current_source_before_writing_an_engram(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "scope-ceiling.sqlite3"))
    source = await source_cell(store, scope_path="project.outside")

    with pytest.raises(BrainValidationError, match="target scope"):
        await _curator(store).curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project-a",
            command=_command(
                source.cell_id, target_scope=SearchScope(mode="exact", path="project.allowed")
            ),
        )

    assert _engram_write_counts(store) == (0, 0, 0, 0, 0, 0, 0)


@pytest.mark.asyncio
async def test_curator_accepts_current_source_within_a_narrow_descendant_scope(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "scope-child.sqlite3"))
    source = await source_cell(store, scope_path="project.allowed.child")

    record = await _curator(store).curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project-a",
        command=_command(
            source.cell_id,
            target_scope=SearchScope(mode="descendants", path="project.allowed", max_depth=1),
        ),
    )

    assert record.provenance.scope == SearchScope(mode="exact", path="project.allowed.child")
    assert _engram_write_counts(store)[0] == 1


@pytest.mark.asyncio
async def test_curator_composes_v8_terminal_owner_with_a_narrow_current_cell(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    """A project attestation stays scope-neutral beside the Cell memory path."""
    store = SqliteBrainStore(str(tmp_path / "scope-v8-owner.sqlite3"))
    source = await source_cell(store, scope_path="memory.private")
    trace_id, graph_run_id = uuid4(), uuid4()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, "
            "payload_digest, terminal_status, metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(trace_id),
                TENANT_ID,
                "scope-test-agent",
                USER_ID,
                str(graph_run_id),
                "a" * 64,
                "succeeded",
                json_dumps(
                    {
                        "project_id": "project-a",
                        "source_scope_path": terminal_project_scope_path(
                            tenant_id=TENANT_ID, project_id="project-a"
                        ),
                    }
                ),
                json_dumps({"outcome": "succeeded"}),
            ),
        )
    command = _command(
        source.cell_id, target_scope=SearchScope(mode="exact", path="memory.private")
    )
    record = await _curator(store).curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project-a",
        command=command.model_copy(
            update={
                "evidence_refs": (
                    *command.evidence_refs,
                    EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),
                )
            }
        ),
    )

    assert record.provenance.scope == SearchScope(mode="exact", path="memory.private")
    assert record.provenance.owner_receipts[0].source_scope == SearchScope(mode="tenant")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ("execution_trace", "brain_synapse"))
@pytest.mark.parametrize(
    ("scope_name", "target_scope"),
    (
        ("exact", SearchScope(mode="exact", path="memory.private")),
        ("descendants", SearchScope(mode="descendants", path="memory", max_depth=1)),
    ),
)
async def test_curator_rejects_legacy_terminal_owner_under_a_narrow_target_scope(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
    kind: Literal["execution_trace", "brain_synapse"],
    scope_name: str,
    target_scope: SearchScope,
) -> None:
    """Owner receipt re-resolution observes the command scope before Curator writes."""
    store = SqliteBrainStore(str(tmp_path / f"scope-legacy-{kind}-{scope_name}.sqlite3"))
    source = await source_cell(store, scope_path="memory.private")
    with store.get_sqlite_connection() as db:
        reference = _legacy_terminal_owner(db, kind=kind)
    command = _command(source.cell_id, target_scope=target_scope)

    with pytest.raises(BrainValidationError, match="requires v8 scope attestation"):
        await _curator(store).curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project-a",
            command=command.model_copy(
                update={"evidence_refs": (*command.evidence_refs, reference)}
            ),
        )

    assert _engram_write_counts(store) == (0, 0, 0, 0, 0, 0, 0)

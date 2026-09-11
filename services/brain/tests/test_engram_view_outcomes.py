"""Curator outcome-ledger contracts for disposable Engram Views."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.engram_view import EngramViewIndex, EngramViewRequest
from services.brain.tests.engram_sqlite_test_support import command, source_managed_cell

import contextunity.brain.engrams.curator as curator_module
from contextunity.brain.engrams.curator import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import EngramViewPolicySettings
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


def _settings(
    *,
    max_index_bytes: int = 65_536,
    structured_codec_enabled: bool = False,
    minimum_savings_percent: int = 18,
) -> EngramViewPolicySettings:
    return EngramViewPolicySettings(
        enabled=True,
        structured_codec_enabled=structured_codec_enabled,
        max_index_bytes=max_index_bytes,
        max_sections=16,
        minimum_savings_percent=minimum_savings_percent,
        max_fidelity_delta=0,
    )


def _curator(
    store: SqliteBrainStore,
    *,
    max_index_bytes: int = 65_536,
    structured_codec_enabled: bool = False,
    minimum_savings_percent: int = 18,
    reporter: BrainUdbReporter | None = None,
) -> EngramCurator:
    return EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
        view_settings=_settings(
            max_index_bytes=max_index_bytes,
            structured_codec_enabled=structured_codec_enabled,
            minimum_savings_percent=minimum_savings_percent,
        ),
        reporter=reporter,
    )


@pytest.mark.asyncio
async def test_curator_persists_parent_pinned_generated_fidelity_and_regenerated_outcomes(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "outcomes.sqlite3"))
    curator = _curator(store)
    operation_id = uuid4()
    curate_command = command(cell_id=source_managed_cell(store), operation_id=operation_id)
    generated = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=curate_command,
    )

    outcome = await store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(generated.engram_id),
        expected_revision=generated.revision,
        expected_source_hash=generated.source_hash,
        expected_content_hash=generated.content_hash,
    )

    assert outcome is not None
    assert (outcome.status, outcome.pin_state) == ("generated", "pin_set")
    assert outcome.parent_content_hash == generated.content_hash
    assert (
        await store.get_engram_view_generation_outcome(
            tenant_id="tenant-a",
            engram_id=str(generated.engram_id),
            expected_revision=generated.revision,
            expected_source_hash="f" * 64,
            expected_content_hash=generated.content_hash,
        )
        is None
    )

    replayed = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=curate_command,
    )
    refreshed = await store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(replayed.engram_id),
        expected_revision=replayed.revision,
        expected_source_hash=replayed.source_hash,
        expected_content_hash=replayed.content_hash,
    )

    assert replayed == generated
    assert refreshed is not None
    assert (refreshed.status, refreshed.pin_state) == ("regenerated", "pin_refreshed")

    fallback_store = SqliteBrainStore(str(tmp_path / "fallback.sqlite3"))
    fallback_record = await _curator(
        fallback_store, structured_codec_enabled=True, minimum_savings_percent=90
    ).curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command(cell_id=source_managed_cell(fallback_store)),
    )
    fallback = await fallback_store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(fallback_record.engram_id),
        expected_revision=fallback_record.revision,
        expected_source_hash=fallback_record.source_hash,
        expected_content_hash=fallback_record.content_hash,
    )

    assert fallback is not None
    assert (fallback.status, fallback.pin_state) == ("fallback_used", "pin_set")

    fidelity_store = SqliteBrainStore(str(tmp_path / "fidelity.sqlite3"))
    fidelity_reporter = BrainUdbReporter(
        application=UdbApplication(storage=fidelity_store, enabled=True)
    )
    fidelity_record = await _curator(
        fidelity_store, max_index_bytes=1, reporter=fidelity_reporter
    ).curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command(cell_id=source_managed_cell(fidelity_store)),
    )
    fidelity = await fidelity_store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(fidelity_record.engram_id),
        expected_revision=fidelity_record.revision,
        expected_source_hash=fidelity_record.source_hash,
        expected_content_hash=fidelity_record.content_hash,
    )

    assert fidelity is not None
    assert (fidelity.status, fidelity.pin_state) == ("fidelity_failed", "pin_degraded")
    assert (
        await fidelity_store.get_engram_view(
            tenant_id="tenant-a",
            parent=fidelity_record,
            engram_id=str(fidelity_record.engram_id),
            expected_revision=fidelity_record.revision,
            expected_source_hash=fidelity_record.source_hash,
            expected_content_hash=fidelity_record.content_hash,
        )
        is None
    )
    with fidelity_store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 0


@pytest.mark.asyncio
async def test_current_parent_mismatch_persists_pin_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A former generated pin becomes stale instead of authorizing a View response."""
    store = SqliteBrainStore(str(tmp_path / "stale.sqlite3"))
    curator = _curator(store)
    record = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command(cell_id=source_managed_cell(store)),
    )
    request = EngramViewRequest(
        engram_id=record.engram_id,
        scope=record.cache_scope,
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )
    current_parent = record.model_copy(update={"source_hash": "f" * 64})

    async def read_current_parent(**_: object):
        return current_parent

    monkeypatch.setattr(store, "get_engram", read_current_parent)
    assert (
        await curator.get_authorized_engram_view(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            request=request,
        )
        is None
    )
    outcome = await store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )

    assert outcome is not None
    assert (outcome.status, outcome.pin_state) == ("generated", "pin_stale")


def _raise_generation_fault(*_: object, **__: object) -> EngramViewIndex:
    raise RuntimeError("projection fault")


async def _raise_reporter_fault(*_: object, **__: object) -> None:
    raise RuntimeError("reporter fault")


@pytest.mark.asyncio
async def test_actionable_projection_fault_is_ledgered_and_reported_without_canonical_rollback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "fault.sqlite3"))
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    monkeypatch.setattr(curator_module, "generate_engram_view", _raise_generation_fault)

    with pytest.raises(RuntimeError, match="projection fault"):
        await _curator(store, reporter=reporter).curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command(cell_id=source_managed_cell(store), operation_id=uuid4()),
        )
    with store.get_sqlite_connection() as db:
        record = db.execute(
            "SELECT engram_id, revision, source_hash, content_hash FROM engram_revisions"
        ).fetchone()
    assert record is not None
    outcome = await store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=record["engram_id"],
        expected_revision=record["revision"],
        expected_source_hash=record["source_hash"],
        expected_content_hash=record["content_hash"],
    )
    with store.get_sqlite_connection() as db:
        occurrence = db.execute("SELECT fault_code FROM debug_case_occurrences").fetchone()

    assert record["revision"] == 1
    assert outcome is not None
    assert (outcome.status, outcome.pin_state) == ("fidelity_failed", "pin_degraded")
    assert occurrence is not None
    assert occurrence["fault_code"] == "brain.engram.projection.generation_failure"


@pytest.mark.asyncio
async def test_projection_fault_is_preserved_when_all_diagnostic_reporters_fail(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "reporter-fault.sqlite3"))
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    monkeypatch.setattr(curator_module, "generate_engram_view", _raise_generation_fault)
    monkeypatch.setattr(reporter, "report_engram_projection_failure", _raise_reporter_fault)
    monkeypatch.setattr(reporter, "report_engram_curation_failure", _raise_reporter_fault)

    with pytest.raises(RuntimeError, match="projection fault"):
        await _curator(store, reporter=reporter).curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command(cell_id=source_managed_cell(store), operation_id=uuid4()),
        )
    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM engram_revisions").fetchone()

    assert count is not None and count[0] == 1


@pytest.mark.asyncio
async def test_projection_fault_is_preserved_when_only_projection_reporter_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "projection-reporter-fault.sqlite3"))
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    monkeypatch.setattr(curator_module, "generate_engram_view", _raise_generation_fault)
    monkeypatch.setattr(reporter, "report_engram_projection_failure", _raise_reporter_fault)

    with pytest.raises(RuntimeError, match="projection fault"):
        await _curator(store, reporter=reporter).curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command(cell_id=source_managed_cell(store), operation_id=uuid4()),
        )
    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM engram_revisions").fetchone()

    assert count is not None and count[0] == 1


@pytest.mark.asyncio
async def test_projection_fault_is_preserved_when_only_curation_reporter_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "curation-reporter-fault.sqlite3"))
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    monkeypatch.setattr(curator_module, "generate_engram_view", _raise_generation_fault)
    monkeypatch.setattr(reporter, "report_engram_curation_failure", _raise_reporter_fault)

    with pytest.raises(RuntimeError, match="projection fault"):
        await _curator(store, reporter=reporter).curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command(cell_id=source_managed_cell(store), operation_id=uuid4()),
        )
    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM engram_revisions").fetchone()

    assert count is not None and count[0] == 1

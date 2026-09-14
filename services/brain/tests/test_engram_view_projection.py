"""SQLite projection-failure and regeneration contracts for Engram Views."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramRecord
from services.brain.tests.engram_sqlite_test_support import (
    command,
    engram_counts,
    source_managed_cell,
)
from services.brain.tests.test_engram_view import view_settings

import contextunity.brain.engrams.curation_commit as curation_commit_module
from contextunity.brain.engrams.curator import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _raise_projection_fault(record: EngramRecord, settings: object, **_: object) -> EngramViewIndex:
    raise RuntimeError("projection fault")


@pytest.mark.asyncio
async def test_projection_fault_preserves_committed_canonical_engram(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(
            enabled=True, policy_version="contextunity.engram-curation/v1"
        ),
        view_settings=view_settings(),
    )
    before = engram_counts(store, tenant_id="tenant-a")
    monkeypatch.setattr(curation_commit_module, "generate_engram_view", _raise_projection_fault)
    with pytest.raises(RuntimeError, match="projection fault"):
        await curator.curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command(cell_id=source_managed_cell(store)),
        )
    assert engram_counts(store, tenant_id="tenant-a") == tuple(count + 1 for count in before)


@pytest.mark.asyncio
async def test_idempotent_post_commit_regeneration_records_refreshed_pins(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(
            enabled=True, policy_version="contextunity.engram-curation/v1"
        ),
        view_settings=view_settings(),
    )
    curate_command = command(cell_id=source_managed_cell(store))
    first = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=curate_command,
    )
    second = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=curate_command,
    )
    view = await store.get_engram_view(
        tenant_id="tenant-a",
        parent=second,
        engram_id=str(second.engram_id),
        expected_revision=second.revision,
        expected_source_hash=second.source_hash,
        expected_content_hash=second.content_hash,
    )
    assert first == second
    assert view is not None
    assert (view.status, view.pin_state) == ("regenerated", "pin_refreshed")

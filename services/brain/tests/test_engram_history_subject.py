"""SQLite proof that canonical Engram history binds verified authority."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.engrams import EngramHistoryQuery
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import command as _command
from services.brain.tests.engram_sqlite_test_support import (
    source_managed_cell as _source_managed_cell,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_history_rejects_all_row_key_mismatches_against_verified_subject(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "history-subject.sqlite3"))
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    created = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=_source_managed_cell(store)),
    )

    history = await store.get_engram_history(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        engram_id=str(created.engram_id),
        query=EngramHistoryQuery(),
    )

    assert [entry.transition for entry in history] == ["create"]
    for tenant_id, user_id, project_id in (
        ("tenant-b", "user-a", "project-a"),
        ("tenant-a", "user-b", "project-a"),
        ("tenant-a", "user-a", "project-b"),
    ):
        with pytest.raises(BrainValidationError, match="verified subject"):
            await store.get_engram_history(
                subject=subject,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                engram_id=str(created.engram_id),
                query=EngramHistoryQuery(),
            )

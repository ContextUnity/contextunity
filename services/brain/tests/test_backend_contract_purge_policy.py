"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from backend_contract_purge_policy_support import _assert_production_handler_purge
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DeleteCellSourceCommand,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_production_handler_reaches_policy_authorized_purge(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_production_handler_purge(
        sqlite_store,
        tenant_id=f"sqlite-handler-purge-{uuid4().hex}",
        monkeypatch=monkeypatch,
    )


@pytest.mark.asyncio
async def test_postgres_production_handler_reaches_policy_authorized_purge(
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_production_handler_purge(
        postgres_store,
        tenant_id=f"postgres-handler-purge-{uuid4().hex}",
        monkeypatch=monkeypatch,
    )


@pytest.mark.asyncio
async def test_postgres_purge_dependency_limit_counts_hidden_deleted_source_cells(
    postgres_store: PostgresBrainStore,
) -> None:
    """Purge accounting sees non-current Cells that its authorized delete can erase."""
    tenant_id = f"purge-dependency-bound-{uuid4().hex}"
    source = KnowledgeSourceRef(source_key="purge-dependency-bound")
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    created = await postgres_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="purge.dependency_bound",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="dependency-bound source record",
                    presentation=KnowledgePresentation(filename="purge-bound.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    deleted = await postgres_store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
            scope_path="purge.dependency_bound",
            expected_revision_id=created.revision_id,
        ),
        producer_source_type="manual",
    )

    class AllowPurge:
        async def decide(self, **_kwargs: object) -> str:
            return "allow"

    set_core_config(
        BrainConfig(
            source_lifecycle=SourceLifecycleConfig(
                purge_enabled=True,
                max_dependency_rows=3,
            )
        )
    )
    try:
        with pytest.raises(BrainValidationError, match="dependency bound"):
            await SourceLifecycleUseCase(
                postgres_store,
                purge_policy=AllowPurge(),
            ).delete(
                command=DeleteCellSourceCommand(
                    operation_id=uuid4(),
                    subject=subject,
                    source=source,
                    scope_path="purge.dependency_bound",
                    expected_revision_id=deleted.revision_id,
                    purge=True,
                ),
                producer_source_type="manual",
            )
    finally:
        reset_core_config()

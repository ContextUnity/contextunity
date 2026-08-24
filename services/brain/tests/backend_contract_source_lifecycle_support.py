"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from backend_contract_source_lifecycle_evidence import _revision_adapter_evidence
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentationPresentation,
    DocumentSourceRef,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    cell_source_command_hash,
)

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import (
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_source_lifecycle_contract(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    source = KnowledgeSourceRef(source_key="parity-source")
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="parity.source",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="first",
                    search_text="first canonical source revision",
                    presentation=KnowledgePresentation(filename="parity.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    replay_command = CellSourceCommand(
        operation_id=uuid4(),
        subject=subject,
        expected_revision_id=created.revision_id,
        source=source,
        scope_path="parity.source",
        visibility="tenant",
        normalization_profile=profile,
        records=(
            CellSourceRecord(
                record_key="second",
                search_text="second canonical source revision",
                presentation=KnowledgePresentation(filename="parity.txt"),
            ),
        ),
    )
    replaced = await store.apply_cell_source_command(
        command=replay_command,
        producer_source_type="manual",
    )
    assert replaced.outcome == "replaced"
    exact_replay = await store.apply_cell_source_command(
        command=replay_command,
        producer_source_type="manual",
    )
    assert exact_replay.replayed is True
    assert exact_replay.revision_id == replaced.revision_id
    with pytest.raises(SourceOperationConflictError):
        await store.apply_cell_source_command(
            command=replay_command,
            producer_source_type="other-verified-producer",
        )
    conflicting_replay = replay_command.model_copy(
        update={
            "records": (
                CellSourceRecord(
                    record_key="second",
                    search_text="conflicting operation reuse",
                    presentation=KnowledgePresentation(filename="parity.txt"),
                ),
            )
        }
    )
    with pytest.raises(SourceOperationConflictError):
        await store.apply_cell_source_command(
            command=conflicting_replay,
            producer_source_type="manual",
        )
    with pytest.raises(StaleSourceRevisionError):
        await store.apply_cell_source_command(
            command=replay_command.model_copy(
                update={"operation_id": uuid4(), "expected_revision_id": created.revision_id}
            ),
            producer_source_type="manual",
        )
    private_source = KnowledgeSourceRef(source_key="private-parity-source")
    private_subject = CellSourceSubject(tenant_id=tenant_id, user_id="private-owner")
    private_command = CellSourceCommand(
        operation_id=uuid4(),
        subject=private_subject,
        expected_revision_id=None,
        source=private_source,
        scope_path="parity.private_source",
        visibility="user",
        normalization_profile=profile,
        records=(
            CellSourceRecord(
                record_key="private",
                search_text="private source revision",
                presentation=KnowledgePresentation(filename="private-parity.txt"),
            ),
        ),
    )
    private_created = await store.apply_cell_source_command(
        command=private_command,
        producer_source_type="manual",
    )
    owner_receipt = await store.get_cell_source_replay(
        tenant_id=tenant_id,
        user_id="private-owner",
        operation_id=str(private_command.operation_id),
        command_hash=cell_source_command_hash(private_command),
        producer_source_type="manual",
    )
    assert owner_receipt is not None
    assert owner_receipt.replayed is True
    assert owner_receipt.revision_id == private_created.revision_id
    assert (
        await store.get_cell_source_replay(
            tenant_id=tenant_id,
            user_id="same-tenant-other-user",
            operation_id=str(private_command.operation_id),
            command_hash=cell_source_command_hash(private_command),
            producer_source_type="manual",
        )
        is None
    )
    with pytest.raises(SourceLifecycleStateError, match="widen visibility"):
        await store.apply_cell_source_command(
            command=private_command.model_copy(
                update={
                    "operation_id": uuid4(),
                    "expected_revision_id": private_created.revision_id,
                    "visibility": "tenant",
                }
            ),
            producer_source_type="manual",
        )
    private_rows = await store.query_cells(
        tenant_id=tenant_id,
        user_id=private_subject.user_id,
        scope_path="parity.private_source",
    )
    assert [row["content"] for row in private_rows] == ["private source revision"]
    source_path = f"docs/managed-{uuid4().hex}.md"
    documentation_source = DocumentSourceRef(source_path=source_path)
    documentation_created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="_doc"),
            expected_revision_id=None,
            source=documentation_source,
            scope_path="docs.managed",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="documentation-symbols",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="managed documentation source",
                    presentation=DocumentationPresentation(
                        source_path=source_path,
                        symbol="root",
                        doc_type="architecture",
                    ),
                ),
            ),
        ),
        producer_source_type="documentation",
    )
    [managed_documentation] = await store.query_cells(
        tenant_id="_doc",
        scope_path="docs.managed",
    )
    assert documentation_created.state == "active"
    adapter_evidence = await _revision_adapter_evidence(
        store,
        revision_id=documentation_created.revision_id,
    )
    assert adapter_evidence[:2] == ("forge-document-normalizer", "1.0.0")
    assert adapter_evidence[2].startswith("sha256:")
    other_documentation_created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="_doc"),
            expected_revision_id=None,
            source=documentation_source,
            scope_path="docs.other",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="documentation-symbols",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="other workspace documentation source",
                    presentation=DocumentationPresentation(
                        source_path=source_path,
                        symbol="root",
                        doc_type="architecture",
                    ),
                ),
            ),
        ),
        producer_source_type="documentation",
    )
    [other_documentation] = await store.query_cells(
        tenant_id="_doc",
        scope_path="docs.other",
    )
    assert documentation_created.source_id != other_documentation_created.source_id
    assert other_documentation_created.state == "active"
    with pytest.raises(StaleSourceRevisionError):
        await store.delete_cell_source(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id="_doc"),
                source=documentation_source,
                scope_path="docs.managed",
                expected_revision_id=other_documentation_created.revision_id,
            ),
            producer_source_type="documentation",
        )
    with pytest.raises(StaleSourceRevisionError):
        await store.purge_cell_source(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id="_doc"),
                source=documentation_source,
                scope_path="docs.managed",
                expected_revision_id=other_documentation_created.revision_id,
                purge=True,
            ),
            producer_source_type="documentation",
            max_dependency_rows=100,
        )
    assert [
        row["id"] for row in await store.query_cells(tenant_id="_doc", scope_path="docs.managed")
    ] == [managed_documentation["id"]]
    assert [
        row["id"] for row in await store.query_cells(tenant_id="_doc", scope_path="docs.other")
    ] == [other_documentation["id"]]
    if isinstance(store, SqliteBrainStore):
        connection = store._get_connection()
        try:
            # Deliberate corruption fixture: bypass the application DML guard
            # so currentness still proves fail-closed against damaged authority.
            connection.execute("DROP TRIGGER cell_source_revision_cells_no_delete")
            connection.execute(
                "DELETE FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(documentation_created.revision_id),),
            )
            connection.commit()
        finally:
            connection.close()
    else:
        # Deliberate durable corruption is a fixture setup, not an application
        # operation: brain_app must not be able to delete immutable manifests.
        async with store._pool.connection() as connection:
            _ = await connection.execute("SELECT set_config('app.current_tenant', '_doc', true)")
            _ = await connection.execute("SELECT set_config('app.current_user', '*', true)")
            _ = await connection.execute(
                "DELETE FROM cell_source_revision_cells WHERE revision_id = %(revision_id)s",
                {"revision_id": str(documentation_created.revision_id)},
            )
    assert (
        await store.current_cell_ids(
            tenant_id="_doc",
            cell_ids=[str(managed_documentation["id"])],
        )
        == frozenset()
    )
    assert await store.get_cell(tenant_id="_doc", cell_id=str(managed_documentation["id"])) is None
    assert await store.current_cell_ids(
        tenant_id="_doc",
        cell_ids=[str(other_documentation["id"])],
    ) == frozenset({str(other_documentation["id"])})
    current_rows = await store.query_cells(tenant_id=tenant_id, scope_path="parity.source")
    assert [row["content"] for row in current_rows] == ["second canonical source revision"]
    deleted = await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
            scope_path="parity.source",
            expected_revision_id=replaced.revision_id,
        ),
        producer_source_type="manual",
    )
    assert deleted.outcome == "deleted"
    assert await store.query_cells(tenant_id=tenant_id, scope_path="parity.source") == []
    with pytest.raises(SourceLifecycleStateError):
        await store.apply_cell_source_command(
            command=replay_command.model_copy(
                update={
                    "operation_id": uuid4(),
                    "expected_revision_id": deleted.revision_id,
                    "reactivate_deleted": False,
                }
            ),
            producer_source_type="manual",
        )
    reactivated = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=deleted.revision_id,
            reactivate_deleted=True,
            source=source,
            scope_path="parity.source",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="third",
                    search_text="reactivated canonical source revision",
                    presentation=KnowledgePresentation(filename="parity.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    assert reactivated.outcome == "reactivated"

    class AllowPurge:
        async def decide(self, **_kwargs: object) -> str:
            return "allow"

    purge_command = DeleteCellSourceCommand(
        operation_id=uuid4(),
        subject=subject,
        source=source,
        scope_path="parity.source",
        expected_revision_id=reactivated.revision_id,
        purge=True,
    )
    set_core_config(
        BrainConfig(
            source_lifecycle=SourceLifecycleConfig(purge_enabled=True, max_dependency_rows=50_000)
        )
    )
    try:
        purged = await SourceLifecycleUseCase(store, purge_policy=AllowPurge()).delete(
            command=purge_command,
            producer_source_type="manual",
        )
        replayed_purge = await SourceLifecycleUseCase(store).delete(
            command=purge_command,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()
    assert purged.outcome == "purged"
    assert purged.state == "purged"
    assert purged.record_count == 0
    assert replayed_purge.replayed is True
    assert replayed_purge.revision_id == purged.revision_id
    assert await store.query_cells(tenant_id=tenant_id, scope_path="parity.source") == []
    with pytest.raises(SourceLifecycleStateError, match="Purged"):
        await store.apply_cell_source_command(
            command=replay_command.model_copy(
                update={
                    "operation_id": uuid4(),
                    "expected_revision_id": purged.revision_id,
                    "reactivate_deleted": True,
                }
            ),
            producer_source_type="manual",
        )

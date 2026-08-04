"""Shared business-contract checks for SQLite and PostgreSQL stores."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from backend_contract_cell_support import assert_cell_contract
from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentationPresentation,
    DocumentationSourceRef,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchScope
from contextunity.core.udb import (
    DebugCaseQuery,
    FaultOccurrence,
    MitigationAttempt,
    RecoveryEvidence,
    ReopenDebugCase,
    ResolveDebugCase,
    UdbComparisonKey,
)

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.search_cells import (
    AuthorizedSearchScope,
    BrainSearchCellsStore,
    SearchCellsStorageQuery,
)
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.schema import build_rls_sql, build_schema_sql
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.schema import build_core_ddl

_SOURCE_AUTHORITY_TABLES = {
    "cell_sources",
    "cell_source_revisions",
    "cell_source_revision_cells",
}


def test_source_lifecycle_schema_has_exact_authority_tables_and_postgres_rls() -> None:
    """Both backends expose only the three frozen source-authority tables."""
    sqlite_ddl = "\n".join(build_core_ddl())
    postgres_ddl = "\n".join(build_schema_sql(vector_dim=8))
    table_pattern = re.compile(
        r"CREATE TABLE IF NOT EXISTS\s+(cell_sources|cell_source_revisions|cell_source_revision_cells)\b"
    )

    assert set(table_pattern.findall(sqlite_ddl)) == _SOURCE_AUTHORITY_TABLES
    assert set(table_pattern.findall(postgres_ddl)) == _SOURCE_AUTHORITY_TABLES

    rls_ddl = "\n".join(build_rls_sql())
    for table_name in _SOURCE_AUTHORITY_TABLES:
        assert f"ALTER TABLE IF EXISTS {table_name} ENABLE ROW LEVEL SECURITY" in rls_ddl
        assert f"ALTER TABLE IF EXISTS {table_name} FORCE ROW LEVEL SECURITY" in rls_ddl


def _unregistered_profile_command(*, profile_id: str) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="registry-boundary"),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key="registry-boundary"),
        scope_path="registry.boundary",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id=profile_id, profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="direct storage registry boundary",
                presentation=KnowledgePresentation(filename="registry.txt"),
            ),
        ),
    )


@pytest.mark.asyncio
async def test_sqlite_direct_storage_rejects_unknown_and_mismatched_profiles_before_connection(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Direct SQLite callers cannot bypass the closed profile registry."""
    monkeypatch.setattr(
        sqlite_store,
        "_get_connection",
        lambda: (_ for _ in ()).throw(AssertionError("SQLite connection opened")),
    )
    for profile_id in ("unregistered-profile", "documentation-symbols"):
        with pytest.raises(BrainValidationError):
            await sqlite_store.apply_cell_source_command(
                command=_unregistered_profile_command(profile_id=profile_id),
                producer_source_type="manual",
            )


@pytest.mark.asyncio
async def test_postgres_direct_storage_rejects_unknown_and_mismatched_profiles_before_connection(
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Direct PostgreSQL callers cannot bypass the closed profile registry."""

    async def forbidden_connection(*args: object, **kwargs: object) -> object:
        _ = args, kwargs
        raise AssertionError("PostgreSQL connection opened")

    monkeypatch.setattr(postgres_store, "tenant_connection", forbidden_connection)
    for profile_id in ("unregistered-profile", "documentation-symbols"):
        with pytest.raises(BrainValidationError):
            await postgres_store.apply_cell_source_command(
                command=_unregistered_profile_command(profile_id=profile_id),
                producer_source_type="manual",
            )


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqliteBrainStore:
    return SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> PostgresBrainStore:
    dsn = brain_test_dsn
    from psycopg import AsyncConnection, sql

    schema = f"backend_contract_{uuid4().hex}"
    store = PostgresBrainStore(dsn=dsn, schema=schema, pool_min_size=1, pool_max_size=1)
    try:
        await store.ensure_schema()
        yield store
    finally:
        try:
            await store.close()
        finally:
            admin = await AsyncConnection.connect(dsn, autocommit=True)
            try:
                _ = await admin.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )
            finally:
                await admin.close()


async def _assert_udb_mutation_idempotency(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    occurrence = FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id=tenant_id,
        producer_id="parity:udb",
        idempotency_key=f"occurrence:{uuid4()}",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="a" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=UdbComparisonKey(
            tenant_id=tenant_id,
            operation_kind="brain_search",
            subject_ref="brain:search",
            capability_class="brain:search",
        ),
        trace_id=uuid4(),
        graph_run_id=uuid4(),
        occurred_at=datetime(2026, 7, 16, 12, 0, tzinfo=UTC),
    )
    case = await store.report_fault_occurrence(occurrence)
    assert await store.report_fault_occurrence(occurrence) == case
    attempt = MitigationAttempt(
        attempt_id=uuid4(),
        case_id=case.case_id,
        expected_case_revision=case.case_revision,
        kind="retry",
        idempotency_key=f"mitigation:{uuid4()}",
        attempted_at=datetime(2026, 7, 16, 12, 1, tzinfo=UTC),
    )
    mitigated = await store.report_mitigation_attempt(tenant_id=tenant_id, attempt=attempt)
    assert await store.report_mitigation_attempt(tenant_id=tenant_id, attempt=attempt) == mitigated
    with pytest.raises(BrainValidationError, match="conflicting mitigation idempotency key"):
        await store.report_mitigation_attempt(
            tenant_id=tenant_id,
            attempt=attempt.model_copy(
                update={"attempted_at": datetime(2026, 7, 16, 12, 1, 1, tzinfo=UTC)}
            ),
        )

    recovery = RecoveryEvidence(
        recovery_id=uuid4(),
        case_id=case.case_id,
        policy_version=case.policy_version,
        comparison_key=case.comparison_key,
        expected_case_revision=mitigated.case_revision,
        exposure_id=f"recovery:{uuid4()}",
        kind="comparable_success",
        verified_at=datetime(2026, 7, 16, 12, 2, tzinfo=UTC),
    )
    recovered = await store.report_recovery_evidence(tenant_id=tenant_id, evidence=recovery)
    assert await store.report_recovery_evidence(tenant_id=tenant_id, evidence=recovery) == recovered
    resolution = ResolveDebugCase(
        case_id=case.case_id,
        expected_case_revision=recovered.case_revision,
        resolution_id=f"resolution:{uuid4()}",
        resolved_at=datetime(2026, 7, 16, 12, 3, tzinfo=UTC),
    )
    resolved = await store.resolve_debug_case(tenant_id=tenant_id, command=resolution)
    assert await store.resolve_debug_case(tenant_id=tenant_id, command=resolution) == resolved
    with pytest.raises(BrainValidationError, match="conflicting resolution id"):
        await store.resolve_debug_case(
            tenant_id=tenant_id,
            command=resolution.model_copy(
                update={"resolved_at": datetime(2026, 7, 16, 12, 3, 1, tzinfo=UTC)}
            ),
        )

    reopen = ReopenDebugCase(
        case_id=case.case_id,
        expected_case_revision=resolved.case_revision,
        reopen_id=f"reopen:{uuid4()}",
        trigger_occurrence_id=occurrence.occurrence_id,
        reopened_at=datetime(2026, 7, 16, 12, 4, tzinfo=UTC),
    )
    reopened = await store.reopen_debug_case(tenant_id=tenant_id, command=reopen)
    assert await store.reopen_debug_case(tenant_id=tenant_id, command=reopen) == reopened
    with pytest.raises(BrainValidationError, match="conflicting reopen id"):
        await store.reopen_debug_case(
            tenant_id=tenant_id,
            command=reopen.model_copy(
                update={"reopened_at": datetime(2026, 7, 16, 12, 4, 1, tzinfo=UTC)}
            ),
        )

    detail = await store.get_debug_case_detail(
        tenant_id=tenant_id,
        case_id=case.case_id,
        history_limit=10,
    )
    assert detail is not None
    assert detail.case == reopened
    assert [item.trace_id for item in detail.occurrences] == [occurrence.trace_id]
    assert [item.attempt_id for item in detail.mitigations] == [attempt.attempt_id]
    assert [item.recovery_id for item in detail.recoveries] == [recovery.recovery_id]
    assert [item.transition_kind for item in detail.transitions] == ["resolved", "reopened"]
    assert await store.query_debug_cases(
        tenant_id=tenant_id,
        query=DebugCaseQuery(trace_id=occurrence.trace_id, limit=10),
    ) == [reopened]
    assert (
        await store.query_debug_cases(
            tenant_id=tenant_id,
            query=DebugCaseQuery(trace_id=uuid4(), limit=10),
        )
        == []
    )


async def _assert_embedding_transition_contract(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="document",
        content="Embedding transition contract",
        source_type="manual",
    )
    content_hash = str(cell["content_hash"])
    accepted = await store.enqueue_embedding_job(
        tenant_id=tenant_id,
        cell_id=str(cell["id"]),
        content_hash=content_hash,
        profile="default",
        max_pending=10,
    )
    assert accepted["status"] == "pending"
    assert accepted["accepted"] is True

    first = (await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=60))[0]
    retry = await store.fail_embedding_job(
        tenant_id=tenant_id,
        job_id=str(first["job_id"]),
        lease_id=str(first["lease_id"]),
        error_code="provider_failure",
    )
    assert retry == {"status": "pending", "retryable": True, "attempt": 1}

    second = (await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=60))[0]
    failed = await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=str(second["job_id"]),
        lease_id=str(second["lease_id"]),
        error_code="provider_failure",
    )
    assert failed == {"status": "failed", "attempt": 2}
    repeated = await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=str(second["job_id"]),
        lease_id=str(second["lease_id"]),
        error_code="provider_failure",
    )
    assert repeated == {"status": "failed", "attempt": 2, "idempotent": True}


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

    documentation_path = f"docs/managed-{uuid4().hex}.md"
    documentation_source = DocumentationSourceRef(source_path=documentation_path)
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
                        source_path=documentation_path,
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
    legacy_delete = await store.delete_documentation_cells(
        tenant_id="_doc",
        targets=[
            (
                str(managed_documentation["id"]),
                str(managed_documentation["content_hash"]),
            )
        ],
    )
    assert legacy_delete == {"status": "conflict", "deleted_count": 0, "expected_count": 1}
    assert (
        await store.get_cell(tenant_id="_doc", cell_id=str(managed_documentation["id"])) is not None
    )
    assert documentation_created.state == "active"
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

    current_rows = await store.query_cells(tenant_id=tenant_id, scope_path="parity.source")
    assert [row["content"] for row in current_rows] == ["second canonical source revision"]
    deleted = await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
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


@pytest.mark.asyncio
async def test_sqlite_business_contract(sqlite_store: SqliteBrainStore) -> None:
    tenant_id = f"sqlite-parity-{uuid4().hex}"
    await assert_cell_contract(sqlite_store, tenant_id=tenant_id)
    await _assert_embedding_transition_contract(sqlite_store, tenant_id=tenant_id)
    await _assert_udb_mutation_idempotency(sqlite_store, tenant_id=tenant_id)
    await _assert_source_lifecycle_contract(sqlite_store, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_sqlite_cell_operations_close_each_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per-call SQLite operations must not accumulate file handles across a suite."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    opened: list[sqlite3.Connection] = []
    original_get_connection = store._get_connection

    def tracked_connection() -> sqlite3.Connection:
        connection = original_get_connection()
        opened.append(connection)
        return connection

    monkeypatch.setattr(store, "_get_connection", tracked_connection)
    tenant_id = "sqlite-connection-lifecycle"
    cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="fact",
        content="close the connection after a write",
        source_type="manual",
    )
    assert await store.query_cells(tenant_id=tenant_id) != []
    assert await store.get_cell(tenant_id=tenant_id, cell_id=str(cell["id"])) is not None
    assert await store.get_debug_case(tenant_id=tenant_id, case_id=uuid4()) is None
    source = KnowledgeSourceRef(source_key="connection-lifecycle")
    subject = CellSourceSubject(tenant_id=tenant_id)
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="connection.lifecycle",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="source connection lifecycle",
                    presentation=KnowledgePresentation(filename="connection.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    deleted = await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
            expected_revision_id=created.revision_id,
        ),
        producer_source_type="manual",
    )
    assert deleted.outcome == "deleted"

    assert len(opened) == 6
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            connection.execute("SELECT 1")


@pytest.mark.asyncio
async def test_postgres_business_contract(postgres_store: PostgresBrainStore) -> None:
    tenant_id = f"postgres-parity-{uuid4().hex}"
    await assert_cell_contract(postgres_store, tenant_id=tenant_id)
    await _assert_embedding_transition_contract(postgres_store, tenant_id=tenant_id)
    await _assert_udb_mutation_idempotency(postgres_store, tenant_id=tenant_id)
    await _assert_source_lifecycle_contract(postgres_store, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_sqlite_source_history_rejects_direct_mutation(
    sqlite_store: SqliteBrainStore,
) -> None:
    """Accepted revisions and manifest members are immutable under SQLite DML."""
    tenant_id = f"sqlite-immutable-{uuid4().hex}"
    created = await sqlite_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="immutable-source"),
            scope_path="immutable.source",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="immutable source revision",
                    presentation=KnowledgePresentation(filename="immutable.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    connection = sqlite_store._get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="accepted source revisions are immutable"):
            connection.execute(
                "UPDATE cell_source_revisions SET record_count = 0 WHERE revision_id = ?",
                (str(created.revision_id),),
            )
        with pytest.raises(sqlite3.IntegrityError, match="accepted source manifests are immutable"):
            connection.execute(
                "DELETE FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(created.revision_id),),
            )
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_postgres_concurrent_first_create_replays_exact_operation(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent first creation with one operation returns one applied receipt and replay."""
    from contextunity.brain.storage.postgres.store import source_lifecycle

    tenant_id = f"postgres-concurrent-{uuid4().hex}"
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key=f"first-create-{uuid4().hex}"),
        scope_path="concurrent.first_create",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="knowledge",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="concurrent first creation",
                presentation=KnowledgePresentation(filename="concurrent.txt"),
            ),
        ),
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle.fetch_all

    async def synchronized_source_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "identity_hash" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle, "fetch_all", synchronized_source_lookup)
    try:
        first, second = await asyncio.gather(
            postgres_store.apply_cell_source_command(
                command=command,
                producer_source_type="manual",
            ),
            contender.apply_cell_source_command(
                command=command,
                producer_source_type="manual",
            ),
        )
    finally:
        await contender.close()

    assert len({first.source_id, second.source_id}) == 1
    assert len({first.revision_id, second.revision_id}) == 1
    assert sorted((first.replayed, second.replayed)) == [False, True]

    replacement = command.model_copy(
        update={
            "operation_id": uuid4(),
            "expected_revision_id": first.revision_id,
            "records": (
                CellSourceRecord(
                    record_key="root",
                    search_text="concurrent replacement",
                    presentation=KnowledgePresentation(filename="concurrent.txt"),
                ),
            ),
        }
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        replaced, replayed = await asyncio.gather(
            postgres_store.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            ),
            contender.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            ),
        )
    finally:
        await contender.close()

    assert len({replaced.revision_id, replayed.revision_id}) == 1
    assert sorted((replaced.replayed, replayed.replayed)) == [False, True]


@pytest.mark.asyncio
async def test_postgres_concurrent_operation_reuse_with_different_commands_is_typed(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Different commands sharing an operation UUID conflict without partial state."""
    from contextunity.brain.storage.postgres.store import source_lifecycle

    tenant_id = f"postgres-operation-conflict-{uuid4().hex}"
    operation_id = uuid4()
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")

    def command_for(source_key: str) -> CellSourceCommand:
        return CellSourceCommand(
            operation_id=operation_id,
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key=source_key),
            scope_path="concurrent.operation_conflict",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text=f"operation conflict {source_key}",
                    presentation=KnowledgePresentation(filename="conflict.txt"),
                ),
            ),
        )

    first_command = command_for(f"first-{uuid4().hex}")
    second_command = command_for(f"second-{uuid4().hex}")
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle.fetch_all

    async def synchronized_source_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "identity_hash" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle, "fetch_all", synchronized_source_lookup)
    try:
        results = await asyncio.gather(
            postgres_store.apply_cell_source_command(
                command=first_command,
                producer_source_type="manual",
            ),
            contender.apply_cell_source_command(
                command=second_command,
                producer_source_type="manual",
            ),
            return_exceptions=True,
        )
    finally:
        await contender.close()

    accepted = [result for result in results if isinstance(result, CellSourceResult)]
    rejected = [result for result in results if isinstance(result, SourceOperationConflictError)]
    assert len(accepted) == 1
    assert len(rejected) == 1
    async with await postgres_store.tenant_connection(tenant_id) as conn:
        cursor = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM cell_sources WHERE tenant_id = %(tenant_id)s),
                (SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = %(tenant_id)s),
                (SELECT COUNT(*) FROM cells WHERE tenant_id = %(tenant_id)s)
            """,
            {"tenant_id": tenant_id},
        )
        assert await cursor.fetchone() == (1, 1, 1)


@pytest.mark.asyncio
async def test_postgres_concurrent_delete_replays_exact_operation(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent DeleteDocument CAS calls return one deletion receipt and one replay."""
    from contextunity.brain.storage.postgres.store import source_lifecycle

    tenant_id = f"postgres-delete-replay-{uuid4().hex}"
    source = KnowledgeSourceRef(source_key=f"delete-replay-{uuid4().hex}")
    subject = CellSourceSubject(tenant_id=tenant_id)
    created = await postgres_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="concurrent.delete_replay",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="concurrent delete replay",
                    presentation=KnowledgePresentation(filename="delete.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    delete_command = DeleteCellSourceCommand(
        operation_id=uuid4(),
        subject=subject,
        source=source,
        expected_revision_id=created.revision_id,
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle.fetch_all

    async def synchronized_delete_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "current_revision_id" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle, "fetch_all", synchronized_delete_lookup)
    try:
        first, second = await asyncio.gather(
            postgres_store.delete_cell_source(
                command=delete_command,
                producer_source_type="manual",
            ),
            contender.delete_cell_source(
                command=delete_command,
                producer_source_type="manual",
            ),
        )
    finally:
        await contender.close()

    assert first.outcome == second.outcome == "deleted"
    assert first.revision_id == second.revision_id
    assert sorted((first.replayed, second.replayed)) == [False, True]


async def _assert_exact_replay_survives_c0_limit_narrowing(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key=f"replay-after-limit-{uuid4().hex}"),
        scope_path="replay.limit_change",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="knowledge",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="one",
                search_text="first replay record",
                presentation=KnowledgePresentation(filename="replay.txt"),
            ),
            CellSourceRecord(
                record_key="two",
                search_text="second replay record",
                presentation=KnowledgePresentation(filename="replay.txt"),
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_records=2)))
        accepted = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
        set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_records=1)))
        replay = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    assert replay.replayed is True
    assert replay.revision_id == accepted.revision_id


@pytest.mark.asyncio
async def test_sqlite_exact_replay_survives_c0_limit_narrowing(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_exact_replay_survives_c0_limit_narrowing(
        sqlite_store,
        tenant_id=f"sqlite-replay-limit-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_exact_replay_survives_c0_limit_narrowing(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_exact_replay_survives_c0_limit_narrowing(
        postgres_store,
        tenant_id=f"postgres-replay-limit-{uuid4().hex}",
    )


def _seed_pre_v16_cells(
    db_path: Path,
    *,
    source_id: str | None = None,
    source_revision_id: str | None = None,
    source_record_key: str | None = None,
) -> None:
    """Create the physical v15 Cells shape without lifecycle constraints."""
    content = "legacy standalone Cell"
    content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="manual", metadata={}),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="concept",
        content=content,
    )
    with sqlite3.connect(db_path) as db:
        db.executescript(
            """
            CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO schema_meta (key, value) VALUES ('schema_version', '15');
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                user_id TEXT,
                cell_kind TEXT DEFAULT 'concept',
                source_type TEXT,
                source_id TEXT,
                source_ref TEXT,
                title TEXT,
                content TEXT NOT NULL,
                struct_data TEXT,
                keywords_text TEXT,
                scope_path TEXT,
                content_hash TEXT,
                confidence REAL NOT NULL DEFAULT 0.5,
                visibility TEXT NOT NULL DEFAULT 'tenant',
                created_at TEXT,
                updated_at TEXT
            );
            """
        )
        db.execute(
            """
            INSERT INTO cells (
                id, tenant_id, cell_kind, source_type, source_id, content, struct_data,
                content_hash, confidence, visibility
            ) VALUES (?, ?, 'concept', 'manual', ?, ?, '{}', ?, 0.5, 'tenant')
            """,
            ("legacy-cell", "tenant-a", source_id, content, content_hash),
        )
        if source_revision_id is not None or source_record_key is not None:
            db.execute("ALTER TABLE cells ADD COLUMN source_revision_id TEXT")
            db.execute("ALTER TABLE cells ADD COLUMN source_record_key TEXT")
            db.execute(
                "UPDATE cells SET source_revision_id=?, source_record_key=? WHERE id='legacy-cell'",
                (source_revision_id, source_record_key),
            )


def _seed_pre_v16_cells_with_dependents(db_path: Path) -> None:
    """Attach durable FK dependents that a Cells rebuild must preserve."""
    _seed_pre_v16_cells(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(
            """
            CREATE TABLE durable_cell_references (
                reference_id TEXT PRIMARY KEY,
                cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE
            );
            CREATE TABLE restrictive_cell_references (
                reference_id TEXT PRIMARY KEY,
                cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE RESTRICT
            );
            INSERT INTO durable_cell_references (reference_id, cell_id)
                VALUES ('cascade-reference', 'legacy-cell');
            INSERT INTO restrictive_cell_references (reference_id, cell_id)
                VALUES ('restrict-reference', 'legacy-cell');
            """
        )


@pytest.mark.asyncio
async def test_sqlite_pre_v16_cells_rebuild_preserves_dependent_durable_rows(
    tmp_path: Path,
) -> None:
    """A lifecycle rebuild must neither cascade nor reject FK dependents."""
    db_path = tmp_path / "pre-v16-with-dependents.sqlite3"
    _seed_pre_v16_cells_with_dependents(db_path)

    _ = SqliteBrainStore(db_path=str(db_path), vector_dim=8)

    with sqlite3.connect(db_path) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute(
            "SELECT cell_id FROM durable_cell_references WHERE reference_id='cascade-reference'"
        ).fetchone() == ("legacy-cell",)
        assert db.execute(
            "SELECT cell_id FROM restrictive_cell_references WHERE reference_id='restrict-reference'"
        ).fetchone() == ("legacy-cell",)


@pytest.mark.asyncio
async def test_sqlite_pre_v16_cells_rebuild_preserves_standalone_cells_and_enforces_lifecycle_fk(
    tmp_path: Path,
) -> None:
    """Startup must rebuild v15 Cells before accepting a canonical source revision."""
    db_path = tmp_path / "pre-v16.sqlite3"
    _seed_pre_v16_cells(db_path)

    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)

    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT content FROM cells WHERE id='legacy-cell'").fetchone() == (
            "legacy standalone Cell",
        )
        cells_sql = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='cells'"
        ).fetchone()[0]
        assert "cell_source_revisions" in cells_sql
        assert "source_revision_id IS NULL AND source_record_key IS NULL" in cells_sql
        foreign_keys = db.execute("PRAGMA foreign_key_list(cells)").fetchall()
        assert any(foreign_key[2] == "cell_source_revisions" for foreign_key in foreign_keys)
        assert db.execute(
            "SELECT value FROM schema_meta WHERE key='schema_version'"
        ).fetchone() == ("16",)

    result = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="tenant-a"),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="post-upgrade-source"),
            scope_path="post.upgrade",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="first",
                    search_text="canonical source after SQLite upgrade",
                    presentation=KnowledgePresentation(filename="upgrade.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    assert result.outcome == "created"


def test_sqlite_pre_v16_partial_lifecycle_provenance_fails_without_schema_version_bump(
    tmp_path: Path,
) -> None:
    """A partial aggregate reference must remain unaccepted rather than silently rebuilt."""
    db_path = tmp_path / "partial-pre-v16.sqlite3"
    _seed_pre_v16_cells(
        db_path,
        source_revision_id="11111111-1111-4111-8111-111111111111",
    )

    with pytest.raises(sqlite3.IntegrityError, match="partial source lifecycle provenance"):
        _ = SqliteBrainStore(db_path=str(db_path), vector_dim=8)

    with sqlite3.connect(db_path) as db:
        assert db.execute(
            "SELECT value FROM schema_meta WHERE key='schema_version'"
        ).fetchone() == ("15",)
        cells_sql = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='cells'"
        ).fetchone()[0]
        assert "cell_source_revisions" not in cells_sql
        assert db.execute(
            "SELECT source_revision_id, source_record_key FROM cells WHERE id='legacy-cell'"
        ).fetchone() == ("11111111-1111-4111-8111-111111111111", None)


@pytest.mark.asyncio
async def test_search_currentness_filters_stale_source_cells_before_candidate_limit(
    tmp_path: Path,
) -> None:
    """A current Cell must survive 100 higher-ranked stale candidates."""
    store = SqliteBrainStore(db_path=str(tmp_path / "currentness.sqlite3"), vector_dim=8)
    subject = CellSourceSubject(tenant_id="tenant-a")
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    source = KnowledgeSourceRef(source_key="candidate-limit-source")
    query_text = "currentness candidate marker"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="currentness.candidates",
            visibility="tenant",
            normalization_profile=profile,
            records=tuple(
                CellSourceRecord(
                    record_key=f"stale-{index:03d}",
                    search_text=f"{query_text} stale {index}",
                    presentation=KnowledgePresentation(filename="currentness.txt"),
                )
                for index in range(101)
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE cells SET title=? WHERE source_revision_id=?",
            (query_text, str(created.revision_id)),
        )
        db.commit()

    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="currentness.candidates",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="current",
                    search_text=f"{query_text} current",
                    presentation=KnowledgePresentation(filename="currentness.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )

    cells = await BrainSearchCellsStore(store).search_cells(
        query=SearchCellsStorageQuery(
            query_text=query_text,
            query_vector=(),
            cell_kinds=(),
            source_types=(),
            metadata_filter=SearchCellsMetadataFilter(),
            limit=1,
        ),
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
    )

    assert replaced.outcome == "replaced"
    assert [cell.content for cell in cells] == [f"{query_text} current"]


@pytest.mark.asyncio
async def test_sqlite_vector_search_removes_superseded_source_vectors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A capped sqlite-vec KNN query cannot be occupied by superseded source Cells."""
    from contextunity.brain.storage.sqlite import search as sqlite_search
    from contextunity.brain.storage.sqlite.codecs import vec_to_bytes

    store = SqliteBrainStore(db_path=str(tmp_path / "currentness-vectors.sqlite3"), vector_dim=8)
    if not store.has_sqlite_vec():
        pytest.skip("sqlite-vec unavailable")
    monkeypatch.setattr(sqlite_search, "_SQLITE_VEC_MAX_K", 1)
    tenant_id = "tenant-a"
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    source = KnowledgeSourceRef(source_key="vector-currentness-source")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="currentness.vectors",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="superseded vector source",
                    presentation=KnowledgePresentation(filename="vector-currentness.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        stale_cell = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?",
            (str(created.revision_id),),
        ).fetchone()
        assert stale_cell is not None
        db.execute(
            "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
            (stale_cell["id"], vec_to_bytes([0.0] * 8)),
        )
        db.commit()

    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="currentness.vectors",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="current vector source",
                    presentation=KnowledgePresentation(filename="vector-currentness.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        current_cell = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?",
            (str(replaced.revision_id),),
        ).fetchone()
        assert current_cell is not None
        db.execute(
            "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
            (current_cell["id"], vec_to_bytes([0.1] * 8)),
        )
        db.commit()

    cells = await BrainSearchCellsStore(store).search_cells(
        query=SearchCellsStorageQuery(
            query_text="no text match",
            query_vector=(0.0,) * 8,
            cell_kinds=(),
            source_types=(),
            metadata_filter=SearchCellsMetadataFilter(),
            limit=1,
        ),
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
    )

    assert [cell.id for cell in cells] == [str(current_cell["id"])]
    with store.get_sqlite_connection() as db:
        vector_ids = [
            str(row["node_id"])
            for row in db.execute("SELECT node_id FROM vec_cells ORDER BY node_id").fetchall()
        ]
    assert vector_ids == [str(current_cell["id"])]


async def _assert_traversal_excludes_replaced_source_managed_target(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")

    async def apply_source(
        *,
        source_key: str,
        scope_path: str,
        expected_revision_id: UUID | None,
        content: str,
    ) -> CellSourceResult:
        return await store.apply_cell_source_command(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                expected_revision_id=expected_revision_id,
                source=KnowledgeSourceRef(source_key=source_key),
                scope_path=scope_path,
                visibility="tenant",
                normalization_profile=profile,
                records=(
                    CellSourceRecord(
                        record_key="root",
                        search_text=content,
                        presentation=KnowledgePresentation(filename=f"{source_key}.md"),
                    ),
                ),
            ),
            producer_source_type="manual",
        )

    source_scope = "graph.currentness.source"
    target_scope = "graph.currentness.target"
    source_cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="concept",
        content="source endpoint",
        source_type="manual",
        scope_path=source_scope,
    )
    target = await apply_source(
        source_key="currentness-edge-target",
        scope_path=target_scope,
        expected_revision_id=None,
        content="target endpoint",
    )
    target_cells = await store.query_cells(tenant_id=tenant_id, scope_path=target_scope)
    assert len(target_cells) == 1
    source_cell_id = UUID(str(source_cell["id"]))
    target_cell_id = UUID(str(target_cells[0]["id"]))
    if isinstance(store, PostgresBrainStore):
        edge_id = uuid4()
        edge_revision_id = uuid4()
        async with await store.tenant_connection(tenant_id) as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO cell_edge_revisions (
                        tenant_id, edge_id, revision_id, revision_number,
                        source_cell_id, target_cell_id, relation, weight,
                        evidence_refs, review, origin, content_hash
                    ) VALUES (
                        %(tenant_id)s, %(edge_id)s, %(revision_id)s, 1,
                        %(source_cell_id)s, %(target_cell_id)s, %(relation)s, 0.5,
                        '[]'::jsonb, '{"review_state":"not_required","review_ref":null}'::jsonb,
                        'api', %(content_hash)s
                    )
                    """,
                    {
                        "tenant_id": tenant_id,
                        "edge_id": str(edge_id),
                        "revision_id": str(edge_revision_id),
                        "source_cell_id": str(source_cell_id),
                        "target_cell_id": str(target_cell_id),
                        "relation": CellRelation.SUPPORTS.value,
                        "content_hash": "sha256:" + "0" * 64,
                    },
                )
                await conn.execute(
                    """
                    INSERT INTO cell_edges (
                        tenant_id, edge_id, source_cell_id, target_cell_id,
                        relation, current_revision_id
                    ) VALUES (
                        %(tenant_id)s, %(edge_id)s, %(source_cell_id)s, %(target_cell_id)s,
                        %(relation)s, %(revision_id)s
                    )
                    """,
                    {
                        "tenant_id": tenant_id,
                        "edge_id": str(edge_id),
                        "source_cell_id": str(source_cell_id),
                        "target_cell_id": str(target_cell_id),
                        "relation": CellRelation.SUPPORTS.value,
                        "revision_id": str(edge_revision_id),
                    },
                )
    else:
        created = await store.create_cell_edges(
            tenant_id=tenant_id,
            user_id=None,
            request=CreateCellEdgesInput(
                tenant_id=tenant_id,
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=source_cell_id,
                        target_cell_id=target_cell_id,
                        relation=CellRelation.SUPPORTS,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            ),
        )
        assert created.decision == "applied"

    replaced = await apply_source(
        source_key="currentness-edge-target",
        scope_path=target_scope,
        expected_revision_id=target.revision_id,
        content="replacement target endpoint",
    )
    assert target.outcome == "created"
    assert replaced.outcome == "replaced"

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        request=TraverseCellGraphInput(
            tenant_id=tenant_id,
            entrypoint_ids=(source_cell_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert traversal.edges == ()


@pytest.mark.asyncio
async def test_sqlite_traversal_excludes_replaced_source_managed_target(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_traversal_excludes_replaced_source_managed_target(
        sqlite_store,
        tenant_id=f"sqlite-traversal-currentness-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_traversal_excludes_replaced_source_managed_target(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_traversal_excludes_replaced_source_managed_target(
        postgres_store,
        tenant_id=f"postgres-traversal-currentness-{uuid4().hex}",
    )

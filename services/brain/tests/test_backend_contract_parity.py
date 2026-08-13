"""Shared business-contract checks for SQLite and PostgreSQL stores."""

from __future__ import annotations

import asyncio
import re
import sqlite3
import sys
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from backend_contract_cell_support import assert_cell_contract
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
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
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.cell_source import (
    BookPresentation,
    BookSourceRef,
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentationPresentation,
    DocumentSourceRef,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    QaPresentation,
    QaSourceRef,
    VideoPresentation,
    VideoSourceRef,
    WebPresentation,
    WebSourceRef,
    cell_source_command_hash,
)
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchScope
from contextunity.core.types import JsonDict
from contextunity.core.udb import (
    DebugCaseQuery,
    FaultOccurrence,
    MitigationAttempt,
    RecoveryEvidence,
    ReopenDebugCase,
    ResolveDebugCase,
    UdbComparisonKey,
)
from postgres_test_store import migrated_postgres_store

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import (
    BrainConfig,
    GraphEnrichmentConfig,
    SourceLifecycleConfig,
)
from contextunity.brain.core.exceptions import (
    BrainGraphError,
    BrainValidationError,
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.graph_enrichment import ImmutableSourceRevisionSnapshot
from contextunity.brain.search_cells import (
    AuthorizedSearchScope,
    BrainSearchCellsStore,
    SearchCellsStorageQuery,
)
from contextunity.brain.service.handlers import cell_write
from contextunity.brain.service.handlers.cell_write import CellWriteHandlersMixin
from contextunity.brain.source_lifecycle import (
    SourceLifecycleUseCase,
    compose_source_lifecycle_use_case,
)
from contextunity.brain.storage.admin_factory import create_admin_ops
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.schema import build_rls_sql, build_schema_sql
from contextunity.brain.storage.postgres.store.helpers import PgConnection, fetch_all
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.schema import SCHEMA_VERSION, build_core_ddl

_SOURCE_AUTHORITY_TABLES = {
    "cell_sources",
    "cell_source_revisions",
    "cell_source_revision_cells",
}


class _CellWriteService(CellWriteHandlersMixin):
    pass


async def _assert_allowlisted_profile_kind_pairs(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    cases = (
        (
            KnowledgeSourceRef(source_key="profile-proof-knowledge"),
            KnowledgePresentation(filename="knowledge.md"),
            "knowledge",
        ),
        (
            BookSourceRef(book_key="profile-proof-book"),
            BookPresentation(book_title="Profile Proof Book"),
            "book",
        ),
        (
            QaSourceRef(session_key="profile-proof-qa"),
            QaPresentation(question="Question", answer="Answer"),
            "qa",
        ),
        (
            VideoSourceRef(video_id="profile-proof-video"),
            VideoPresentation(video_id="profile-proof-video"),
            "video",
        ),
        (
            WebSourceRef(crawl_seed_url="https://example.test/profile-proof"),
            WebPresentation(url="https://example.test/profile-proof"),
            "web",
        ),
        (
            DocumentSourceRef(source_path="docs/profile-proof.md"),
            DocumentationPresentation(
                source_path="docs/profile-proof.md",
                symbol="profile-proof",
                doc_type="architecture",
            ),
            "documentation-symbols",
        ),
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    for index, (source, presentation, profile_id) in enumerate(cases):
        result = await store.apply_cell_source_command(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                expected_revision_id=None,
                source=source,
                scope_path=f"profile.proof_{index}",
                visibility="tenant",
                normalization_profile=NormalizationProfile(
                    profile_id=profile_id,
                    profile_version="1.0.0",
                ),
                records=(
                    CellSourceRecord(
                        record_key="root",
                        search_text=f"{profile_id} allowlist proof",
                        presentation=presentation,
                    ),
                ),
            ),
            producer_source_type="documentation"
            if profile_id == "documentation-symbols"
            else "manual",
        )
        assert result.outcome == "created"


async def _assert_production_handler_purge(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = KnowledgeSourceRef(source_key="production-handler-purge")
    subject = CellSourceSubject(tenant_id=tenant_id)
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="purge.production_handler",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="production handler purge proof",
                    presentation=KnowledgePresentation(filename="purge-proof.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    configured = BrainConfig(
        source_lifecycle=SourceLifecycleConfig(
            purge_enabled=True,
            max_dependency_rows=50_000,
        )
    )
    set_core_config(configured)
    monkeypatch.setattr(
        cell_write,
        "extract_token_from_context",
        lambda _context: ContextToken(
            token_id="authorized-purge-client",
            permissions=(Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE),
            allowed_tenants=(tenant_id,),
        ),
    )
    service = _CellWriteService.__new__(_CellWriteService)
    service.storage = store
    service.source_lifecycle_use_case = compose_source_lifecycle_use_case(store)
    service.embedder = None
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": str(uuid4()),
            "subject": {"tenant_id": tenant_id, "user_id": None},
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "production-handler-purge",
            },
            "scope_path": "purge.production_handler",
            "expected_revision_id": str(created.revision_id),
            "purge": True,
        }
    ).to_protobuf(contextunit_pb2)
    try:
        response = await service.DeleteDocument(request, SimpleNamespace())
        result = ContextUnit.from_protobuf(response).payload
        assert result["outcome"] == "purged"
        assert result["state"] == "purged"
        assert await store.query_cells(tenant_id=tenant_id) == []
    finally:
        reset_core_config()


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
    select_policy = next(
        statement
        for statement in build_rls_sql()
        if "CREATE POLICY cells_tenant_isolation_select ON cells" in statement
    )
    assert "JOIN cell_source_revision_cells AS current_manifest" in select_policy
    assert "current_source.current_revision_id = cells.source_revision_id" in select_policy
    assert "current_source.state = 'active'" in select_policy
    for table_name in ("cell_source_revisions", "cell_source_revision_cells"):
        source_policy = next(
            statement
            for statement in build_rls_sql()
            if f"CREATE POLICY {table_name}_tenant_isolation_select ON {table_name}" in statement
        )
        assert "FROM cell_sources AS source" in source_policy
        assert "source.visibility = 'tenant'" in source_policy
        assert f"{table_name}_tenant_isolation_insert" in source_policy
        assert "source.user_id IS NULL" in source_policy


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
    schema = f"backend_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        yield store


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


async def _revision_adapter_evidence(
    store: BrainStorageProtocol,
    *,
    revision_id: UUID,
) -> tuple[str, str, str]:
    """Read the server-resolved evidence plus prove no public detail reached the manifest."""
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            revision = connection.execute(
                "SELECT resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest "
                "FROM cell_source_revisions WHERE revision_id = ?",
                (str(revision_id),),
            ).fetchone()
            details = connection.execute(
                "SELECT adapter_detail FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(revision_id),),
            ).fetchall()
        if revision is None:
            raise AssertionError("Source revision was not persisted")
        name, version, digest = tuple(revision)
        if (
            not isinstance(name, str)
            or not isinstance(version, str)
            or not isinstance(digest, str)
            or any(detail[0] is not None for detail in details)
        ):
            raise AssertionError("Source revision did not preserve trusted adapter evidence")
        return name, version, digest

    if isinstance(store, PostgresBrainStore):
        async with await store.tenant_connection("_doc") as connection:
            revisions = await fetch_all(
                connection,
                """
                SELECT resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                FROM cell_source_revisions
                WHERE revision_id = %(revision_id)s
                """,
                {"revision_id": str(revision_id)},
            )
            details = await fetch_all(
                connection,
                """
                SELECT adapter_detail FROM cell_source_revision_cells
                WHERE revision_id = %(revision_id)s
                """,
                {"revision_id": str(revision_id)},
            )
        if len(revisions) != 1:
            raise AssertionError("Source revision was not persisted")
        revision = revisions[0]
        name = revision.get("resolved_adapter_name")
        version = revision.get("resolved_adapter_version")
        digest = revision.get("resolved_adapter_digest")
        if (
            not isinstance(name, str)
            or not isinstance(version, str)
            or not isinstance(digest, str)
            or any(detail.get("adapter_detail") is not None for detail in details)
        ):
            raise AssertionError("Source revision did not preserve trusted adapter evidence")
        return name, version, digest

    raise AssertionError("Unsupported lifecycle storage backend")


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


@pytest.mark.asyncio
async def test_sqlite_business_contract(sqlite_store: SqliteBrainStore) -> None:
    tenant_id = f"sqlite-parity-{uuid4().hex}"
    await assert_cell_contract(sqlite_store, tenant_id=tenant_id)
    await _assert_embedding_transition_contract(sqlite_store, tenant_id=tenant_id)
    await _assert_udb_mutation_idempotency(sqlite_store, tenant_id=tenant_id)
    await _assert_source_lifecycle_contract(sqlite_store, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_sqlite_accepts_every_allowlisted_profile_kind_pair(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_allowlisted_profile_kind_pairs(sqlite_store, tenant_id="profile-proof-sqlite")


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
            scope_path="connection.lifecycle",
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
async def test_postgres_accepts_every_allowlisted_profile_kind_pair(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_allowlisted_profile_kind_pairs(postgres_store, tenant_id="profile-proof-postgres")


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
async def test_sqlite_source_managed_cell_payload_is_immutable_but_embedding_is_derived(
    sqlite_store: SqliteBrainStore,
) -> None:
    tenant_id = f"sqlite-cell-immutable-{uuid4().hex}"
    created = await sqlite_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="immutable-cell-source"),
            scope_path="immutable.cell",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="immutable source payload",
                    presentation=KnowledgePresentation(filename="immutable-cell.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [cell] = await sqlite_store.query_cells(tenant_id=tenant_id, scope_path="immutable.cell")
    cell_id = str(cell["id"])
    connection = sqlite_store._get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="source-managed Cell mutation"):
            connection.execute(
                "UPDATE cells SET struct_data = ? WHERE id = ?",
                ('{"forged":true}', cell_id),
            )
        with pytest.raises(sqlite3.IntegrityError, match="source-managed Cell mutation"):
            connection.execute(
                "UPDATE cells SET content = ? WHERE id = ?",
                ("forged payload", cell_id),
            )
        updated = connection.execute(
            "UPDATE cells SET updated_at = updated_at WHERE id = ?",
            (cell_id,),
        )
        assert updated.rowcount == 1
        assert created.record_count == 1
    finally:
        connection.close()


async def _create_snapshot_tamper_fixture(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> tuple[CellSourceResult, str | None, str, str, str]:
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key=f"tamper-source-{uuid4().hex}"),
            scope_path="tamper.source",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="durable snapshot tamper proof",
                    presentation=KnowledgePresentation(filename="tamper.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [cell] = await store.query_cells(tenant_id=tenant_id, scope_path="tamper.source")
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            revision = connection.execute(
                "SELECT manifest_hash FROM cell_source_revisions WHERE revision_id = ?",
                (str(created.revision_id),),
            ).fetchone()
            manifest = connection.execute(
                "SELECT reference_label FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(created.revision_id),),
            ).fetchone()
        assert revision is not None and isinstance(revision[0], str)
        assert manifest is not None and (manifest[0] is None or isinstance(manifest[0], str))
        assert isinstance(cell["content"], str)
        assert isinstance(cell["scope_path"], str)
        return created, manifest[0], revision[0], cell["content"], cell["scope_path"]

    assert isinstance(store, PostgresBrainStore)
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT manifest.reference_label, revision.manifest_hash,
                   cells.content, cells.scope_path::text AS scope_path
            FROM cell_source_revision_cells AS manifest
            JOIN cell_source_revisions AS revision ON revision.revision_id = manifest.revision_id
            JOIN cells ON cells.id = manifest.cell_id
            WHERE manifest.tenant_id = %(tenant_id)s
              AND manifest.revision_id = %(revision_id)s
            """,
            {"tenant_id": tenant_id, "revision_id": str(created.revision_id)},
        )
    assert len(rows) == 1
    reference_label = rows[0]["reference_label"]
    manifest_hash = rows[0]["manifest_hash"]
    content = rows[0]["content"]
    scope_path = rows[0]["scope_path"]
    assert reference_label is None or isinstance(reference_label, str)
    assert isinstance(manifest_hash, str)
    assert isinstance(content, str)
    assert isinstance(scope_path, str)
    return created, reference_label, manifest_hash, content, scope_path


def _sqlite_lifecycle_trigger(name: str) -> str:
    statement = next(
        statement
        for statement in build_core_ddl()
        if f"CREATE TRIGGER IF NOT EXISTS {name}" in statement
    )
    return statement


def _apply_sqlite_snapshot_tamper(
    store: SqliteBrainStore,
    *,
    revision_id: UUID,
    cell_id: str,
    tamper: str,
) -> None:
    connection = store._get_connection()
    try:
        if tamper == "manifest_reference":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revision_cells_no_update")
            connection.execute(
                "UPDATE cell_source_revision_cells SET reference_label = ? WHERE revision_id = ?",
                ("tampered-reference", str(revision_id)),
            )
        elif tamper == "manifest_hash":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revisions_no_update")
            connection.execute(
                "UPDATE cell_source_revisions SET manifest_hash = ? WHERE revision_id = ?",
                ("tampered-manifest-hash", str(revision_id)),
            )
        elif tamper == "cell_content":
            connection.execute("DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard")
            connection.execute(
                "UPDATE cells SET content = ? WHERE id = ?",
                ("tampered durable content", cell_id),
            )
        elif tamper == "cell_provenance":
            connection.execute("DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard")
            connection.execute(
                "UPDATE cells SET scope_path = ? WHERE id = ?",
                ("tampered.scope", cell_id),
            )
        else:
            raise AssertionError(f"Unknown snapshot tamper: {tamper}")
        connection.commit()
    finally:
        connection.close()


def _restore_sqlite_snapshot_tamper(
    store: SqliteBrainStore,
    *,
    revision_id: UUID,
    cell_id: str,
    reference_label: str | None,
    manifest_hash: str,
    content: str,
    scope_path: str,
    tamper: str,
) -> None:
    connection = store._get_connection()
    try:
        if tamper == "manifest_reference":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revision_cells_no_update")
            connection.execute(
                "UPDATE cell_source_revision_cells SET reference_label = ? WHERE revision_id = ?",
                (reference_label, str(revision_id)),
            )
            connection.execute(_sqlite_lifecycle_trigger("cell_source_revision_cells_no_update"))
        elif tamper == "manifest_hash":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revisions_no_update")
            connection.execute(
                "UPDATE cell_source_revisions SET manifest_hash = ? WHERE revision_id = ?",
                (manifest_hash, str(revision_id)),
            )
            connection.execute(_sqlite_lifecycle_trigger("cell_source_revisions_no_update"))
        elif tamper in {"cell_content", "cell_provenance"}:
            connection.execute("DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard")
            connection.execute(
                "UPDATE cells SET content = ?, scope_path = ? WHERE id = ?",
                (content, scope_path, cell_id),
            )
            connection.execute(_sqlite_lifecycle_trigger("cells_source_managed_immutable_guard"))
        else:
            raise AssertionError(f"Unknown snapshot tamper: {tamper}")
        connection.commit()
        if tamper in {
            "manifest_reference",
            "manifest_hash",
            "cell_content",
            "cell_provenance",
        }:
            trigger_name = (
                "cell_source_revision_cells_no_update"
                if tamper == "manifest_reference"
                else "cell_source_revisions_no_update"
                if tamper == "manifest_hash"
                else "cells_source_managed_immutable_guard"
            )
            assert (
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                    (trigger_name,),
                ).fetchone()[0]
                == trigger_name
            )
    finally:
        connection.close()


async def _postgres_snapshot_mutation(
    store: PostgresBrainStore,
    *,
    tenant_id: str,
    statement: str,
    params: dict[str, object],
    disable_cell_guard: bool,
) -> None:
    from psycopg import AsyncConnection, sql

    connection = await AsyncConnection.connect(store._dsn)
    try:
        await connection.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(store.schema))
        )
        await connection.execute(
            "SELECT set_config('app.current_tenant', %(tenant_id)s, true)",
            {"tenant_id": tenant_id},
        )
        await connection.execute("SELECT set_config('app.current_user', '*', true)")
        try:
            if disable_cell_guard:
                await connection.execute(
                    "ALTER TABLE cells DISABLE TRIGGER cells_source_managed_immutable_guard"
                )
            mutation = await connection.execute(statement, params)
            assert mutation.rowcount == 1
            if disable_cell_guard:
                await connection.execute(
                    "ALTER TABLE cells ENABLE TRIGGER cells_source_managed_immutable_guard"
                )
            await connection.commit()
        except BaseException:
            await connection.rollback()
            raise
        if disable_cell_guard:
            trigger = await connection.execute(
                """
                SELECT tgenabled FROM pg_trigger
                WHERE tgname = 'cells_source_managed_immutable_guard'
                """
            )
            assert await trigger.fetchone() == ("O",)
    finally:
        await connection.close()


async def _assert_snapshot_tamper_rejected(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    tamper: str,
) -> None:
    (
        created,
        reference_label,
        manifest_hash,
        content,
        scope_path,
    ) = await _create_snapshot_tamper_fixture(store, tenant_id=tenant_id)
    [cell] = await store.query_cells(tenant_id=tenant_id, scope_path="tamper.source")
    cell_id = str(cell["id"])
    if isinstance(store, SqliteBrainStore):
        try:
            _apply_sqlite_snapshot_tamper(
                store,
                revision_id=created.revision_id,
                cell_id=cell_id,
                tamper=tamper,
            )
            with pytest.raises(BrainGraphError, match=_snapshot_tamper_message(tamper)):
                await store.read_immutable_source_revision(
                    tenant_id=tenant_id,
                    source_id=created.source_id,
                    source_revision_id=created.revision_id,
                )
        finally:
            _restore_sqlite_snapshot_tamper(
                store,
                revision_id=created.revision_id,
                cell_id=cell_id,
                reference_label=reference_label,
                manifest_hash=manifest_hash,
                content=content,
                scope_path=scope_path,
                tamper=tamper,
            )
        return

    assert isinstance(store, PostgresBrainStore)
    if tamper == "manifest_reference":
        statement = (
            "UPDATE cell_source_revision_cells SET reference_label = %(value)s "
            "WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
        )
        params = {
            "value": "tampered-reference",
            "tenant_id": tenant_id,
            "revision_id": str(created.revision_id),
        }
        disable_cell_guard = False
    elif tamper == "manifest_hash":
        statement = (
            "UPDATE cell_source_revisions SET manifest_hash = %(value)s "
            "WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
        )
        params = {
            "value": "tampered-manifest-hash",
            "tenant_id": tenant_id,
            "revision_id": str(created.revision_id),
        }
        disable_cell_guard = False
    elif tamper == "cell_content":
        statement = "UPDATE cells SET content = %(value)s WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
        params = {"value": "tampered durable content", "tenant_id": tenant_id, "cell_id": cell_id}
        disable_cell_guard = True
    elif tamper == "cell_provenance":
        statement = "UPDATE cells SET scope_path = %(value)s::ltree WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
        params = {"value": "tampered.scope", "tenant_id": tenant_id, "cell_id": cell_id}
        disable_cell_guard = True
    else:
        raise AssertionError(f"Unknown snapshot tamper: {tamper}")
    await _postgres_snapshot_mutation(
        store,
        tenant_id=tenant_id,
        statement=statement,
        params=params,
        disable_cell_guard=disable_cell_guard,
    )
    try:
        with pytest.raises(BrainGraphError, match=_snapshot_tamper_message(tamper)):
            await store.read_immutable_source_revision(
                tenant_id=tenant_id,
                source_id=created.source_id,
                source_revision_id=created.revision_id,
            )
    finally:
        if tamper == "manifest_reference":
            statement = (
                "UPDATE cell_source_revision_cells SET reference_label = %(value)s "
                "WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
            )
            params = {
                "value": reference_label,
                "tenant_id": tenant_id,
                "revision_id": str(created.revision_id),
            }
            disable_cell_guard = False
        elif tamper == "manifest_hash":
            statement = (
                "UPDATE cell_source_revisions SET manifest_hash = %(value)s "
                "WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
            )
            params = {
                "value": manifest_hash,
                "tenant_id": tenant_id,
                "revision_id": str(created.revision_id),
            }
            disable_cell_guard = False
        elif tamper == "cell_content":
            statement = "UPDATE cells SET content = %(value)s WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
            params = {"value": content, "tenant_id": tenant_id, "cell_id": cell_id}
            disable_cell_guard = True
        else:
            statement = "UPDATE cells SET scope_path = %(value)s::ltree WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
            params = {"value": scope_path, "tenant_id": tenant_id, "cell_id": cell_id}
            disable_cell_guard = True
        await _postgres_snapshot_mutation(
            store,
            tenant_id=tenant_id,
            statement=statement,
            params=params,
            disable_cell_guard=disable_cell_guard,
        )


def _snapshot_tamper_message(tamper: str) -> str:
    if tamper in {"manifest_reference", "manifest_hash"}:
        return r"^Source snapshot manifest hash is invalid$"
    if tamper == "cell_content":
        return r"^Source snapshot Cell content hash is invalid$"
    if tamper == "cell_provenance":
        return r"^Source snapshot Cell provenance is invalid$"
    raise AssertionError(f"Unknown snapshot tamper: {tamper}")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tamper",
    ("manifest_reference", "manifest_hash", "cell_content", "cell_provenance"),
)
async def test_sqlite_immutable_source_reread_rejects_durable_tamper(
    sqlite_store: SqliteBrainStore,
    tamper: str,
) -> None:
    await _assert_snapshot_tamper_rejected(
        sqlite_store,
        tenant_id=f"sqlite-tamper-{uuid4().hex}",
        tamper=tamper,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tamper",
    ("manifest_reference", "manifest_hash", "cell_content", "cell_provenance"),
)
async def test_postgres_immutable_source_reread_rejects_durable_tamper(
    postgres_store: PostgresBrainStore,
    tamper: str,
) -> None:
    await _assert_snapshot_tamper_rejected(
        postgres_store,
        tenant_id=f"postgres-tamper-{uuid4().hex}",
        tamper=tamper,
    )


@pytest.mark.asyncio
async def test_postgres_immutable_source_reread_holds_replacement_lock(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from psycopg import AsyncConnection

    from contextunity.brain.storage.postgres.store import (
        source_lifecycle_ingest,
        source_lifecycle_snapshot,
    )

    tenant_id = f"postgres-snapshot-lock-{uuid4().hex}"
    source = KnowledgeSourceRef(source_key=f"snapshot-lock-{uuid4().hex}")
    first_command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="snapshot.lock",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="snapshot lock A",
                presentation=KnowledgePresentation(filename="snapshot-lock.txt"),
            ),
        ),
    )
    accepted = await postgres_store.apply_cell_source_command(
        command=first_command,
        producer_source_type="manual",
    )
    replacement = first_command.model_copy(
        update={
            "operation_id": uuid4(),
            "expected_revision_id": accepted.revision_id,
            "records": (
                CellSourceRecord(
                    record_key="root",
                    search_text="snapshot lock B",
                    presentation=KnowledgePresentation(filename="snapshot-lock.txt"),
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
    monitor = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
    reader_lookup = asyncio.Event()
    contender_lookup = asyncio.Event()
    release_reader = asyncio.Event()
    reader_backend_pid: int | None = None
    contender_backend_pid: int | None = None
    original_fetch_all = source_lifecycle_snapshot.fetch_all
    original_contender_fetch_all = source_lifecycle_ingest.fetch_all

    async def paused_snapshot_source_lookup(
        conn: PgConnection,
        query: str,
        params: Mapping[str, object],
    ) -> list[JsonDict]:
        nonlocal reader_backend_pid
        result = await original_fetch_all(conn, query, params)
        statement = query
        if "FROM cell_sources" in statement and "FOR NO KEY UPDATE" in statement:
            pid_result = await conn.execute("SELECT pg_backend_pid()")
            pid_row = await pid_result.fetchone()
            if not pid_row or not isinstance(pid_row[0], int):
                raise AssertionError("reader backend PID was not reported by PostgreSQL")
            reader_backend_pid = pid_row[0]
            reader_lookup.set()
            await release_reader.wait()
        return result

    async def captured_contender_source_lookup(
        conn: PgConnection,
        query: str,
        params: Mapping[str, object],
    ) -> list[JsonDict]:
        nonlocal contender_backend_pid
        statement = query
        if "FROM cell_sources" in statement and "FOR UPDATE" in statement:
            pid_result = await conn.execute("SELECT pg_backend_pid()")
            pid_row = await pid_result.fetchone()
            if not pid_row or not isinstance(pid_row[0], int):
                raise AssertionError("contender backend PID was not reported by PostgreSQL")
            contender_backend_pid = pid_row[0]
            contender_lookup.set()
        return await original_contender_fetch_all(conn, query, params)

    monkeypatch.setattr(
        source_lifecycle_snapshot,
        "fetch_all",
        paused_snapshot_source_lookup,
    )
    monkeypatch.setattr(source_lifecycle_ingest, "fetch_all", captured_contender_source_lookup)
    reader_task = asyncio.create_task(
        postgres_store.read_immutable_source_revision(
            tenant_id=tenant_id,
            source_id=accepted.source_id,
            source_revision_id=accepted.revision_id,
        )
    )
    replacement_task: asyncio.Task[CellSourceResult] | None = None
    try:
        await asyncio.wait_for(reader_lookup.wait(), timeout=5)
        replacement_task = asyncio.create_task(
            contender.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            )
        )
        try:
            await asyncio.wait_for(asyncio.shield(replacement_task), timeout=0.2)
        except TimeoutError:
            pass
        else:
            raise AssertionError("replacement committed before the snapshot lock was released")

        await asyncio.wait_for(contender_lookup.wait(), timeout=5)
        assert reader_backend_pid is not None
        assert contender_backend_pid is not None
        blocked = False
        async with asyncio.timeout(5):
            while not blocked:
                cursor = await monitor.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_stat_activity AS activity
                        WHERE activity.pid = %(contender_pid)s
                          AND activity.wait_event_type = 'Lock'
                          AND activity.state = 'active'
                          AND activity.query ILIKE '%%FROM cell_sources%%'
                          AND activity.query ILIKE '%%FOR UPDATE%%'
                          AND %(reader_pid)s = ANY(pg_blocking_pids(activity.pid))
                    )
                    """,
                    {
                        "contender_pid": contender_backend_pid,
                        "reader_pid": reader_backend_pid,
                    },
                )
                row = await cursor.fetchone()
                blocked = bool(row and row[0])
                if not blocked:
                    await asyncio.sleep(0)
        assert not replacement_task.done()

        release_reader.set()
        snapshot, replaced = await asyncio.wait_for(
            asyncio.gather(reader_task, replacement_task), timeout=5
        )
        assert snapshot.members[0].content == "snapshot lock A"
        assert replaced.revision_id != accepted.revision_id
        current = await postgres_store.query_cells(
            tenant_id=tenant_id,
            scope_path="snapshot.lock",
        )
        assert [row["content"] for row in current] == ["snapshot lock B"]
    finally:
        release_reader.set()
        tasks = (reader_task, replacement_task)
        for task in tasks:
            if task is not None and not task.done():
                task.cancel()
        await asyncio.gather(*(task for task in tasks if task is not None), return_exceptions=True)
        monkeypatch.setattr(source_lifecycle_snapshot, "fetch_all", original_fetch_all)
        await monitor.close()
        await contender.close()


@pytest.mark.asyncio
async def test_sqlite_immutable_source_reread_holds_replacement_lock(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SQLite rereads hold the source head stable until their transaction commits.

    Sensitivity mutation: changing the reader's ``BEGIN IMMEDIATE`` to deferred
    ``BEGIN`` lets the replacement commit while the reader is paused.
    """

    class CursorProxy:
        def __init__(
            self,
            cursor: sqlite3.Cursor,
            *,
            after_begin: threading.Event | None = None,
            before_begin: threading.Event | None = None,
            release: threading.Event | None = None,
        ) -> None:
            self._cursor = cursor
            self._after_begin = after_begin
            self._before_begin = before_begin
            self._release = release

        def execute(
            self,
            statement: str,
            parameters: tuple[object, ...] = (),
        ) -> sqlite3.Cursor:
            normalized = " ".join(statement.split()).upper()
            if normalized in {"BEGIN", "BEGIN IMMEDIATE"}:
                if self._before_begin is not None:
                    self._before_begin.set()
                result = self._cursor.execute(statement, parameters)
                if self._after_begin is not None:
                    self._after_begin.set()
                if self._release is not None:
                    self._release.wait()
                return result
            return self._cursor.execute(statement, parameters)

        def executemany(
            self,
            statement: str,
            parameters: list[tuple[object, ...]],
        ) -> sqlite3.Cursor:
            return self._cursor.executemany(statement, parameters)

        def fetchone(self) -> sqlite3.Row | None:
            return self._cursor.fetchone()

        def fetchall(self) -> list[sqlite3.Row]:
            return self._cursor.fetchall()

    class ConnectionProxy:
        def __init__(self, connection: sqlite3.Connection, cursor: CursorProxy) -> None:
            self._connection = connection
            self._cursor = cursor

        def cursor(self) -> CursorProxy:
            return self._cursor

        def execute(
            self,
            statement: str,
            parameters: tuple[object, ...] = (),
        ) -> sqlite3.Cursor:
            return self._connection.execute(statement, parameters)

        def commit(self) -> None:
            self._connection.commit()

        def rollback(self) -> None:
            self._connection.rollback()

        def close(self) -> None:
            self._connection.close()

    tenant_id = f"sqlite-snapshot-lock-{uuid4().hex}"
    source = KnowledgeSourceRef(source_key=f"snapshot-lock-{uuid4().hex}")
    first_command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="snapshot.lock",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="snapshot lock A",
                presentation=KnowledgePresentation(filename="snapshot-lock.txt"),
            ),
        ),
    )
    accepted = await asyncio.to_thread(
        asyncio.run,
        sqlite_store.apply_cell_source_command(
            command=first_command,
            producer_source_type="manual",
        ),
    )
    replacement = first_command.model_copy(
        update={
            "operation_id": uuid4(),
            "expected_revision_id": accepted.revision_id,
            "records": (
                CellSourceRecord(
                    record_key="root",
                    search_text="snapshot lock B",
                    presentation=KnowledgePresentation(filename="snapshot-lock.txt"),
                ),
            ),
        }
    )
    contender = await asyncio.to_thread(
        SqliteBrainStore,
        db_path=str(sqlite_store.db_path),
        vector_dim=sqlite_store.vector_dim,
    )
    reader_after_begin = threading.Event()
    contender_before_begin = threading.Event()
    contender_after_begin = threading.Event()
    release_reader = threading.Event()
    reader_connection: sqlite3.Connection | None = None
    contender_connection: sqlite3.Connection | None = None
    reader_task: asyncio.Task[ImmutableSourceRevisionSnapshot] | None = None
    replacement_task: asyncio.Task[CellSourceResult] | None = None
    original_reader_connection = sqlite_store._get_connection
    original_contender_connection = contender._get_connection

    def open_with_busy_timeout(
        opener: Callable[[], sqlite3.Connection],
    ) -> sqlite3.Connection:
        connection = opener()
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    try:
        reader_connection = await asyncio.to_thread(
            open_with_busy_timeout,
            original_reader_connection,
        )
        contender_connection = await asyncio.to_thread(
            open_with_busy_timeout,
            original_contender_connection,
        )
        reader_cursor = CursorProxy(
            reader_connection.cursor(),
            after_begin=reader_after_begin,
            release=release_reader,
        )
        contender_cursor = CursorProxy(
            contender_connection.cursor(),
            before_begin=contender_before_begin,
            after_begin=contender_after_begin,
        )
        assert reader_connection is not None
        assert contender_connection is not None
        monkeypatch.setattr(
            sqlite_store,
            "_get_connection",
            lambda: ConnectionProxy(reader_connection, reader_cursor),
        )
        monkeypatch.setattr(
            contender,
            "_get_connection",
            lambda: ConnectionProxy(contender_connection, contender_cursor),
        )

        reader_task = asyncio.create_task(
            asyncio.to_thread(
                asyncio.run,
                sqlite_store.read_immutable_source_revision(
                    tenant_id=tenant_id,
                    source_id=accepted.source_id,
                    source_revision_id=accepted.revision_id,
                ),
            )
        )
        reader_acquired = await asyncio.wait_for(
            asyncio.to_thread(reader_after_begin.wait, 5),
            timeout=6,
        )
        assert reader_acquired, "reader did not acquire its transaction before timeout"
        replacement_task = asyncio.create_task(
            asyncio.to_thread(
                asyncio.run,
                contender.apply_cell_source_command(
                    command=replacement,
                    producer_source_type="manual",
                ),
            )
        )
        contender_reached_begin = await asyncio.wait_for(
            asyncio.to_thread(contender_before_begin.wait, 5),
            timeout=6,
        )
        assert contender_reached_begin, "contender did not reach its begin before timeout"
        assert not contender_after_begin.is_set()
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(replacement_task), timeout=0.2)
        assert not replacement_task.done()

        release_reader.set()
        snapshot, replaced = await asyncio.wait_for(
            asyncio.shield(asyncio.gather(reader_task, replacement_task)),
            timeout=5,
        )
        assert snapshot.members[0].content == "snapshot lock A"
        assert snapshot.source_revision_id == accepted.revision_id
        assert replaced.revision_id != accepted.revision_id
        assert replaced.previous_revision_id == accepted.revision_id
        monkeypatch.undo()
        current = await asyncio.to_thread(
            asyncio.run,
            sqlite_store.query_cells(tenant_id=tenant_id, scope_path="snapshot.lock"),
        )
        assert [row["content"] for row in current] == ["snapshot lock B"]
    finally:
        release_reader.set()
        primary_error = sys.exc_info()[1]
        tasks = tuple(task for task in (reader_task, replacement_task) if task is not None)
        cleanup_errors: list[BaseException] = []
        pending_tasks = set(tasks)
        if tasks:
            _, pending_tasks = await asyncio.wait(tasks, timeout=5)
            if pending_tasks:
                cleanup_errors.append(
                    TimeoutError("SQLite lock worker cleanup did not finish before timeout")
                )
                _, pending_tasks = await asyncio.wait(tasks)
            for task in tasks:
                try:
                    task.result()
                except BaseException as error:
                    if error is not primary_error:
                        cleanup_errors.append(error)

        if not pending_tasks:
            if reader_connection is not None:
                try:
                    reader_connection.close()
                except BaseException as error:
                    cleanup_errors.append(error)
            if contender_connection is not None:
                try:
                    contender_connection.close()
                except BaseException as error:
                    cleanup_errors.append(error)
            try:
                await contender.close()
            except BaseException as error:
                cleanup_errors.append(error)

        if cleanup_errors:
            errors = [error for error in (primary_error, *cleanup_errors) if error is not None]
            if len(errors) == 1:
                raise errors[0]
            raise BaseExceptionGroup("SQLite lock regression cleanup failed", errors)


@pytest.mark.asyncio
async def test_postgres_concurrent_first_create_replays_exact_operation(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent first creation with one operation returns one applied receipt and replay."""
    from contextunity.brain.storage.postgres.store import source_lifecycle_ingest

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
    original_fetch_all = source_lifecycle_ingest.fetch_all

    async def synchronized_source_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "identity_hash" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle_ingest, "fetch_all", synchronized_source_lookup)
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
    from contextunity.brain.storage.postgres.store import source_lifecycle_ingest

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
    original_fetch_all = source_lifecycle_ingest.fetch_all

    async def synchronized_source_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "identity_hash" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle_ingest, "fetch_all", synchronized_source_lookup)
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
    from contextunity.brain.storage.postgres.store import source_lifecycle_delete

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
        scope_path="concurrent.delete_replay",
        expected_revision_id=created.revision_id,
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle_delete.fetch_all

    async def synchronized_delete_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "current_revision_id" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle_delete, "fetch_all", synchronized_delete_lookup)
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


async def _assert_accepted_current_enqueues_before_a_following_replacement(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    source = KnowledgeSourceRef(source_key=f"atomic-graph-{uuid4().hex}")
    first = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="atomic.graph",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="one",
                search_text="first",
                presentation=KnowledgePresentation(filename="first.txt"),
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(graph_enrichment=GraphEnrichmentConfig(enabled=True)))
        accepted = await SourceLifecycleUseCase(store).ingest(
            command=first, producer_source_type="manual"
        )
        replacement = await store.apply_cell_source_command(
            command=first.model_copy(
                update={"operation_id": uuid4(), "expected_revision_id": accepted.revision_id}
            ),
            producer_source_type="manual",
        )
        replay = await SourceLifecycleUseCase(store).ingest(
            command=first,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    claims = await store.claim_graph_enrichment_jobs(
        tenant_id=tenant_id,
        limit=1,
        claimant_id="atomic-enqueue-test",
        lease_ttl_seconds=60,
    )
    assert replacement.revision_id != accepted.revision_id
    assert replay.replayed is True
    assert replay.revision_id == accepted.revision_id
    assert len(claims) == 1
    assert claims[0].job.ref.source_revision_id == accepted.revision_id


async def _assert_graph_job_binds_to_reread_snapshot(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=VideoSourceRef(video_id=f"video-{uuid4().hex}"),
        scope_path="graph.snapshot_digest",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="video", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="presentation",
                search_text="revision-bound video source",
                presentation=VideoPresentation(
                    video_id="video-proof",
                    video_name="Presentation title",
                    video_url="https://video.example/presentation",
                    timestamp="12:34",
                ),
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(graph_enrichment=GraphEnrichmentConfig(enabled=True)))
        accepted = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    claims = await store.claim_graph_enrichment_jobs(
        tenant_id=tenant_id,
        limit=1,
        claimant_id="snapshot-digest-test",
        lease_ttl_seconds=60,
    )
    assert len(claims) == 1
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant_id,
        source_id=accepted.source_id,
        source_revision_id=accepted.revision_id,
    )
    assert claims[0].job.ref.snapshot_digest == snapshot.snapshot_digest()
    [member] = snapshot.members
    assert (
        member.title,
        member.reference_label,
        member.reference_locator,
        member.reference_anchor,
    ) == (
        "Presentation title",
        "Presentation title",
        "https://video.example/presentation",
        "12:34",
    )


@pytest.mark.asyncio
async def test_sqlite_graph_job_binds_to_reread_snapshot(sqlite_store: SqliteBrainStore) -> None:
    await _assert_graph_job_binds_to_reread_snapshot(
        sqlite_store,
        tenant_id=f"sqlite-snapshot-digest-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_graph_job_binds_to_reread_snapshot(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_graph_job_binds_to_reread_snapshot(
        postgres_store,
        tenant_id=f"postgres-snapshot-digest-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_sqlite_accepted_current_enqueues_before_a_following_replacement(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_accepted_current_enqueues_before_a_following_replacement(
        sqlite_store,
        tenant_id=f"sqlite-atomic-graph-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_accepted_current_enqueues_before_a_following_replacement(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_accepted_current_enqueues_before_a_following_replacement(
        postgres_store,
        tenant_id=f"postgres-atomic-graph-{uuid4().hex}",
    )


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
        ).fetchone() == (str(SCHEMA_VERSION),)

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
        # This test models a pre-existing corrupted database. The production
        # trigger rejects the same direct write; remove it only to seed the
        # corruption that currentness must fail closed against, then restore it.
        db.execute("DROP TRIGGER cells_source_managed_immutable_guard")
        db.execute(
            "UPDATE cells SET title=? WHERE source_revision_id=?",
            (query_text, str(created.revision_id)),
        )
        db.execute(
            """
            CREATE TRIGGER cells_source_managed_immutable_guard
            BEFORE UPDATE ON cells
            WHEN OLD.source_id IS NOT NULL
              OR OLD.source_revision_id IS NOT NULL
              OR OLD.source_record_key IS NOT NULL
            BEGIN
                SELECT CASE WHEN
                    NEW.id IS NOT OLD.id
                    OR NEW.tenant_id IS NOT OLD.tenant_id
                    OR NEW.user_id IS NOT OLD.user_id
                    OR NEW.cell_kind IS NOT OLD.cell_kind
                    OR NEW.source_type IS NOT OLD.source_type
                    OR NEW.source_ref IS NOT OLD.source_ref
                    OR NEW.title IS NOT OLD.title
                    OR NEW.content IS NOT OLD.content
                    OR NEW.struct_data IS NOT OLD.struct_data
                    OR NEW.keywords_text IS NOT OLD.keywords_text
                    OR NEW.content_hash IS NOT OLD.content_hash
                    OR NEW.scope_path IS NOT OLD.scope_path
                    OR NEW.confidence IS NOT OLD.confidence
                    OR NEW.visibility IS NOT OLD.visibility
                    OR NEW.source_id IS NOT OLD.source_id
                    OR NEW.source_revision_id IS NOT OLD.source_revision_id
                    OR NEW.source_record_key IS NOT OLD.source_record_key
                THEN RAISE(ABORT, 'source-managed Cell mutation requires lifecycle replacement')
                END;
            END
            """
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


async def _assert_replaced_source_is_absent_from_all_currentness_consumers(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Exercise reader, lease completion, and CellEdge validation through storage."""
    subject = CellSourceSubject(tenant_id=tenant_id)
    source = KnowledgeSourceRef(source_key="wave2-currentness-consumer")
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="wave2.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="obsolete wave two currentness marker",
                    presentation=KnowledgePresentation(filename="wave2-currentness.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [obsolete] = await store.query_cells(tenant_id=tenant_id, scope_path="wave2.currentness")
    target = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="fact",
        content="current standalone CellEdge endpoint",
        source_type="manual",
    )
    enqueued = await store.enqueue_embedding_job(
        tenant_id=tenant_id,
        cell_id=str(obsolete["id"]),
        content_hash=str(obsolete["content_hash"]),
        profile="default",
        max_pending=8,
    )
    [lease] = await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=30)
    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="wave2.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="current wave two currentness marker",
                    presentation=KnowledgePresentation(filename="wave2-currentness.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    obsolete_id = UUID(str(obsolete["id"]))

    search = await store.hybrid_search(
        query_text="obsolete wave two currentness marker",
        query_vec=[0.0] * 8,
        tenant_id=tenant_id,
        current_only=False,
    )
    endpoints = await store.validate_cell_edge_endpoints(
        tenant_id=tenant_id,
        user_id=None,
        endpoint_pairs=((obsolete_id, UUID(str(target["id"]))),),
    )
    evidence = await store.validate_cell_edge_evidence(
        tenant_id=tenant_id,
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=obsolete_id),),
    )
    completion = await store.complete_embedding_job(
        tenant_id=tenant_id,
        job_id=str(enqueued["job_id"]),
        lease_id=str(lease["lease_id"]),
        vector=[0.1] * 8,
    )
    admin_ops = create_admin_ops(store)
    replacement_admin_cells = await admin_ops.get_cells(
        tenant_id=tenant_id,
        kind=None,
        limit=10,
    )
    replacement_status = await store.get_embedding_status(
        tenant_id=tenant_id,
        cell_id=str(obsolete["id"]),
        content_hash=None,
        profile="default",
    )
    replacement_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=tenant_id)
    replacement_global_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=None)
    [current] = await store.query_cells(tenant_id=tenant_id, scope_path="wave2.currentness")
    deletion_job = await store.enqueue_embedding_job(
        tenant_id=tenant_id,
        cell_id=str(current["id"]),
        content_hash=str(current["content_hash"]),
        profile="default",
        max_pending=8,
    )
    [deletion_lease] = await store.claim_embedding_jobs(
        tenant_id=tenant_id,
        limit=1,
        lease_seconds=30,
    )
    deleted = await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=replaced.revision_id,
            source=source,
            scope_path="wave2.currentness",
        ),
        producer_source_type="manual",
    )
    current_id = UUID(str(current["id"]))
    deleted_search = await store.hybrid_search(
        query_text="current wave two currentness marker",
        query_vec=[0.0] * 8,
        tenant_id=tenant_id,
        current_only=False,
    )
    deleted_endpoints = await store.validate_cell_edge_endpoints(
        tenant_id=tenant_id,
        user_id=None,
        endpoint_pairs=((current_id, UUID(str(target["id"]))),),
    )
    deleted_evidence = await store.validate_cell_edge_evidence(
        tenant_id=tenant_id,
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=current_id),),
    )
    deleted_completion = await store.complete_embedding_job(
        tenant_id=tenant_id,
        job_id=str(deletion_job["job_id"]),
        lease_id=str(deletion_lease["lease_id"]),
        vector=[0.1] * 8,
    )
    deleted_admin_cells = await admin_ops.get_cells(
        tenant_id=tenant_id,
        kind=None,
        limit=10,
    )
    deleted_status = await store.get_embedding_status(
        tenant_id=tenant_id,
        cell_id=str(current["id"]),
        content_hash=None,
        profile="default",
    )
    deleted_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=tenant_id)
    deleted_global_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=None)

    assert replaced.outcome == "replaced"
    assert search == []
    assert endpoints == (False,)
    assert not evidence
    assert completion == {"status": "skipped", "reason_code": "content_superseded"}
    assert str(obsolete["id"]) not in {str(cell["id"]) for cell in replacement_admin_cells}
    assert replacement_status["status"] == "missing"
    assert replacement_admin_stats["cells"] == {
        "count": 2,
        "by_source_type": {"manual": 2},
    }
    assert replacement_admin_stats["embedding_jobs"] == {
        "pending": 0,
        "processing": 0,
        "ready": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert replacement_global_admin_stats == replacement_admin_stats
    assert deleted.outcome == "deleted"
    assert deleted_search == []
    assert deleted_endpoints == (False,)
    assert not deleted_evidence
    assert deleted_completion == {"status": "skipped", "reason_code": "content_superseded"}
    assert str(current["id"]) not in {str(cell["id"]) for cell in deleted_admin_cells}
    assert deleted_status["status"] == "missing"
    assert deleted_admin_stats["cells"] == {
        "count": 1,
        "by_source_type": {"manual": 1},
    }
    assert deleted_admin_stats["embedding_jobs"] == {
        "pending": 0,
        "processing": 0,
        "ready": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert deleted_global_admin_stats == deleted_admin_stats


@pytest.mark.asyncio
async def test_sqlite_replaced_source_is_absent_from_all_currentness_consumers(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_replaced_source_is_absent_from_all_currentness_consumers(
        sqlite_store,
        tenant_id=f"sqlite-wave2-currentness-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_replaced_source_is_absent_from_all_currentness_consumers(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_replaced_source_is_absent_from_all_currentness_consumers(
        postgres_store,
        tenant_id=f"postgres-wave2-currentness-{uuid4().hex}",
    )


async def _assert_purge_removes_cell_edge_evidence_dependency(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Purge removes an edge whose only source dependency is immutable evidence."""
    subject = CellSourceSubject(tenant_id=tenant_id)
    source = KnowledgeSourceRef(source_key="purge-evidence-dependency")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="wave2.purge.evidence",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="purge-bound source evidence",
                    presentation=KnowledgePresentation(filename="purge-evidence.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [source_cell] = await store.query_cells(tenant_id=tenant_id, scope_path="wave2.purge.evidence")
    left = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="concept",
        content="standalone left endpoint",
        source_type="manual",
        scope_path="wave2.purge.graph",
    )
    right = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="concept",
        content="standalone right endpoint",
        source_type="manual",
        scope_path="wave2.purge.graph",
    )
    left_id = UUID(str(left["id"]))
    right_id = UUID(str(right["id"]))
    source_cell_id = UUID(str(source_cell["id"]))
    assert await store.validate_cell_edge_evidence(
        tenant_id=tenant_id,
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_cell_id),),
    )
    if isinstance(store, PostgresBrainStore):
        async with await store.tenant_connection(tenant_id) as connection:
            assert await store.resolve_cell_edge_evidence(
                connection,
                tenant_id=tenant_id,
                user_id=None,
                project_id=None,
                refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_cell_id),),
                lock=True,
            )
    assert await store.validate_cell_edge_endpoints(
        tenant_id=tenant_id,
        user_id=None,
        endpoint_pairs=((left_id, right_id),),
    ) == (True,)
    edge_result = await store.create_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=left_id,
                    target_cell_id=right_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_cell_id),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert edge_result.decision == "applied", edge_result
    assert await _cell_edge_receipt_counts(store, tenant_id=tenant_id) == (1, 0)

    class AllowPurge:
        async def decide(
            self,
            *,
            command: DeleteCellSourceCommand,
            producer_source_type: str,
        ) -> Literal["allow"]:
            del command, producer_source_type
            return "allow"

    set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(purge_enabled=True)))
    try:
        purged = await SourceLifecycleUseCase(store, purge_policy=AllowPurge()).delete(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                source=source,
                scope_path="wave2.purge.evidence",
                expected_revision_id=created.revision_id,
                purge=True,
            ),
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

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
            entrypoint_ids=(left_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert purged.outcome == "purged"
    assert await store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is None
    assert await _cell_edge_counts(store, tenant_id=tenant_id) == (0, 0)
    assert await _cell_edge_receipt_counts(store, tenant_id=tenant_id) == (0, 0)
    assert traversal.edges == ()


async def _cell_edge_counts(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> tuple[int, int]:
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            edges = connection.execute(
                "SELECT COUNT(*) FROM cell_edges WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
            revisions = connection.execute(
                "SELECT COUNT(*) FROM cell_edge_revisions WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
        assert edges is not None
        assert revisions is not None
        return int(edges[0]), int(revisions[0])
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_edges WHERE tenant_id = %(tenant_id)s)
                    AS edge_count,
                (SELECT COUNT(*)::integer FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s)
                    AS revision_count
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    edge_count = rows[0].get("edge_count")
    revision_count = rows[0].get("revision_count")
    assert isinstance(edge_count, int)
    assert isinstance(revision_count, int)
    return edge_count, revision_count


async def _cell_edge_receipt_counts(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> tuple[int, int]:
    """Count CellEdge replay receipts for purge dependency parity."""
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            commands = connection.execute(
                "SELECT COUNT(*) FROM cell_edge_commands WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
            ingestions = connection.execute(
                "SELECT COUNT(*) FROM cell_edge_ingestions WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
        assert commands is not None
        assert ingestions is not None
        return int(commands[0]), int(ingestions[0])
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_edge_commands WHERE tenant_id = %(tenant_id)s)
                    AS command_count,
                (SELECT COUNT(*)::integer FROM cell_edge_ingestions WHERE tenant_id = %(tenant_id)s)
                    AS ingestion_count
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    command_count = rows[0].get("command_count")
    ingestion_count = rows[0].get("ingestion_count")
    assert isinstance(command_count, int)
    assert isinstance(ingestion_count, int)
    return command_count, ingestion_count


@pytest.mark.asyncio
async def test_sqlite_purge_removes_cell_edge_evidence_dependency(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_purge_removes_cell_edge_evidence_dependency(
        sqlite_store,
        tenant_id=f"sqlite-wave2-purge-evidence-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_purge_removes_cell_edge_evidence_dependency(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_purge_removes_cell_edge_evidence_dependency(
        postgres_store,
        tenant_id=f"postgres-wave2-purge-evidence-{uuid4().hex}",
    )

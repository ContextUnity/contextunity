"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
    cell_source_command_hash,
)
from psycopg import sql
from tests.integration.brain.postgres.support import restricted_schema_owner_connection

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import (
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.source_lifecycle import PurgeDecision, SourceLifecycleUseCase
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def assert_source_lifecycle_contract(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    postgres_dsn: str | None = None,
) -> None:
    source = CellSourceRef(
        source_key="parity-source", source_uri="source://parity-source", kind="knowledge"
    )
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
                    title="parity.txt",
                    payload={"filename": "parity.txt"},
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
                title="parity.txt",
                payload={"filename": "parity.txt"},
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
                    title="parity.txt",
                    payload={"filename": "parity.txt"},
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
    private_source = CellSourceRef(
        source_key="private-parity-source",
        source_uri="source://private-parity-source",
        kind="knowledge",
    )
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
                title="private-parity.txt",
                payload={"filename": "private-parity.txt"},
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
    source_path = "docs/source-parity.md"
    documentation_source = CellSourceRef(
        kind="documentation",
        source_key=source_path,
        source_uri=f"file://{source_path}",
    )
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
                    title="managed documentation source",
                    locator=source_path,
                    payload={
                        "source_path": source_path,
                        "symbol": "root",
                        "doc_type": "architecture",
                    },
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
                    title="other workspace documentation source",
                    locator=source_path,
                    payload={
                        "source_path": source_path,
                        "symbol": "root",
                        "doc_type": "architecture",
                    },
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
        with store.get_sqlite_connection() as connection:
            # Deliberate corruption fixture: bypass the application DML guard
            # so currentness still proves fail-closed against damaged authority.
            connection.execute("DROP TRIGGER cell_source_revision_cells_no_delete")
            connection.execute(
                "DELETE FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(documentation_created.revision_id),),
            )
            connection.commit()
    elif isinstance(store, PostgresBrainStore):
        # Deliberate durable corruption is a fixture setup, not an application
        # operation: brain_app must not be able to delete immutable manifests.
        if postgres_dsn is None:
            raise AssertionError("PostgreSQL lifecycle corruption requires the test DSN")
        async with restricted_schema_owner_connection(postgres_dsn, store.schema) as connection:
            await connection.execute(
                "ALTER TABLE cell_source_revision_cells DISABLE ROW LEVEL SECURITY"
            )
            try:
                deleted_manifest = await connection.execute(
                    "DELETE FROM cell_source_revision_cells WHERE revision_id = %(revision_id)s",
                    {"revision_id": str(documentation_created.revision_id)},
                )
                assert deleted_manifest.rowcount == 1
            finally:
                await connection.execute(
                    "ALTER TABLE cell_source_revision_cells ENABLE ROW LEVEL SECURITY"
                )
                await connection.execute(
                    "ALTER TABLE cell_source_revision_cells FORCE ROW LEVEL SECURITY"
                )
    else:
        raise AssertionError("Unsupported lifecycle storage backend")
    await store.ensure_schema()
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
                    title="parity.txt",
                    payload={"filename": "parity.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    assert reactivated.outcome == "reactivated"

    class AllowPurge:
        async def decide(
            self,
            *,
            command: DeleteCellSourceCommand,
            producer_source_type: str,
        ) -> PurgeDecision:
            del command, producer_source_type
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
        with pytest.raises(StaleSourceRevisionError):
            await SourceLifecycleUseCase(store, purge_policy=AllowPurge()).delete(
                command=purge_command,
                producer_source_type="manual",
            )
    finally:
        reset_core_config()
    assert purged.outcome == "purged"
    assert purged.state == "purged"
    assert purged.record_count == 0
    assert purged.revision_id == reactivated.revision_id
    assert purged.previous_revision_id is None
    assert purged.replayed is False
    await _assert_source_physically_absent(
        store,
        tenant_id=tenant_id,
        source_id=purged.source_id,
        scope_path="parity.source",
    )
    with pytest.raises(StaleSourceRevisionError):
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


async def _assert_source_physically_absent(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    source_id: UUID,
    scope_path: str,
) -> None:
    """Authorized purge leaves no source aggregate, revisions, or current cells."""
    source_key = str(source_id)
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            sources = connection.execute(
                "SELECT COUNT(*) FROM cell_sources WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_key),
            ).fetchone()
            revisions = connection.execute(
                "SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_key),
            ).fetchone()
            manifests = connection.execute(
                "SELECT COUNT(*) FROM cell_source_revision_cells "
                "WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_key),
            ).fetchone()
            cells = connection.execute(
                "SELECT COUNT(*) FROM cells WHERE tenant_id = ? AND source_id = ?",
                (tenant_id, source_key),
            ).fetchone()
        assert sources is not None and revisions is not None
        assert manifests is not None and cells is not None
        assert (int(sources[0]), int(revisions[0]), int(manifests[0]), int(cells[0])) == (
            0,
            0,
            0,
            0,
        )
    elif isinstance(store, PostgresBrainStore):
        async with await store.tenant_connection(tenant_id) as connection:
            rows = await fetch_all(
                connection,
                """
                SELECT
                    (SELECT COUNT(*)::integer FROM cell_sources
                     WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS source_count,
                    (SELECT COUNT(*)::integer FROM cell_source_revisions
                     WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS revision_count,
                    (SELECT COUNT(*)::integer FROM cell_source_revision_cells
                     WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS manifest_count,
                    (SELECT COUNT(*)::integer FROM cells
                     WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS cell_count
                """,
                {"tenant_id": tenant_id, "source_id": source_key},
            )
        assert len(rows) == 1
        assert (
            rows[0].get("source_count"),
            rows[0].get("revision_count"),
            rows[0].get("manifest_count"),
            rows[0].get("cell_count"),
        ) == (0, 0, 0, 0)
    else:
        raise AssertionError("Unsupported lifecycle storage backend")
    assert await store.query_cells(tenant_id=tenant_id, scope_path=scope_path) == []


async def _postgres_source_purge_inventory(
    store: PostgresBrainStore,
    *,
    tenant_id: str,
    source_id: UUID,
) -> tuple[int, str, int, int, int, int]:
    """Read the source head and Brain-owned dependents through the tenant connection."""
    source_key = str(source_id)
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_sources
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS source_count,
                (SELECT current_revision_id FROM cell_sources
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS head_revision_id,
                (SELECT COUNT(*)::integer FROM cell_source_revisions
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS revision_count,
                (SELECT COUNT(*)::integer FROM cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS cell_count,
                (SELECT COUNT(*)::integer FROM cell_source_revision_cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS manifest_count,
                (SELECT COUNT(*)::integer FROM graph_enrichment_heads
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS head_count
            """,
            {"tenant_id": tenant_id, "source_id": source_key},
        )
    assert len(rows) == 1
    source_count = rows[0].get("source_count")
    head_revision_id = rows[0].get("head_revision_id")
    revision_count = rows[0].get("revision_count")
    cell_count = rows[0].get("cell_count")
    manifest_count = rows[0].get("manifest_count")
    head_count = rows[0].get("head_count")
    if (
        not isinstance(source_count, int)
        or not isinstance(head_revision_id, str)
        or not isinstance(revision_count, int)
        or not isinstance(cell_count, int)
        or not isinstance(manifest_count, int)
        or not isinstance(head_count, int)
    ):
        raise AssertionError("PostgreSQL source purge inventory is invalid")
    return (
        source_count,
        head_revision_id,
        revision_count,
        cell_count,
        manifest_count,
        head_count,
    )


async def assert_postgres_purge_fault_rolls_back_and_does_not_leak_authorization(
    store: PostgresBrainStore,
    *,
    tenant_id: str,
    postgres_dsn: str,
) -> None:
    """Fail after authorized dependent delete, then prove rollback and GUC isolation."""
    from psycopg.errors import RaiseException

    source = CellSourceRef(
        source_key="purge-fault-injection-source",
        source_uri="source://purge-fault-injection-source",
        kind="knowledge",
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="parity.purge_fault",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="postgres purge fault-injection source",
                    title="purge-fault.txt",
                    payload={"filename": "purge-fault.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    before = await _postgres_source_purge_inventory(
        store, tenant_id=tenant_id, source_id=created.source_id
    )
    assert before[0] == 1
    assert before[1] == str(created.revision_id)
    assert before[2:] == (1, 1, 1, 0)
    token = uuid4().hex
    function_name = f"test_force_purge_failure_{token}"
    trigger_name = f"test_force_purge_failure_{token}"
    async with restricted_schema_owner_connection(postgres_dsn, store.schema) as connection:
        await connection.execute(
            sql.SQL("""
            CREATE FUNCTION {}() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            BEGIN
                IF current_setting('app.source_purge_authorized', true) IS DISTINCT FROM 'allow' THEN
                    RAISE EXCEPTION 'forced purge failure expected authorized GUC';
                END IF;
                RAISE EXCEPTION 'forced purge failure after authorized dependent delete';
            END
            $$
            """).format(sql.Identifier(function_name))
        )
        await connection.execute(
            sql.SQL("""
            CREATE TRIGGER {}
            AFTER DELETE ON cell_source_revision_cells
            FOR EACH ROW
            EXECUTE FUNCTION {}()
            """).format(sql.Identifier(trigger_name), sql.Identifier(function_name))
        )
    try:
        with pytest.raises(RaiseException, match="forced purge failure after authorized"):
            await store.purge_cell_source(
                command=DeleteCellSourceCommand(
                    operation_id=uuid4(),
                    subject=subject,
                    source=source,
                    scope_path="parity.purge_fault",
                    expected_revision_id=created.revision_id,
                    purge=True,
                ),
                producer_source_type="manual",
                max_dependency_rows=50_000,
            )
    finally:
        async with restricted_schema_owner_connection(postgres_dsn, store.schema) as connection:
            await connection.execute(
                sql.SQL("DROP TRIGGER IF EXISTS {} ON cell_source_revision_cells").format(
                    sql.Identifier(trigger_name)
                )
            )
            await connection.execute(
                sql.SQL("DROP FUNCTION IF EXISTS {}()").format(sql.Identifier(function_name))
            )
    await store.ensure_schema()
    after = await _postgres_source_purge_inventory(
        store, tenant_id=tenant_id, source_id=created.source_id
    )
    assert after == before
    remaining = await store.query_cells(tenant_id=tenant_id, scope_path="parity.purge_fault")
    assert [row["content"] for row in remaining] == ["postgres purge fault-injection source"]
    async with await store.tenant_connection(tenant_id) as connection:
        setting = await connection.execute(
            "SELECT current_setting('app.source_purge_authorized', true)"
        )
        assert await setting.fetchone() != ("allow",)
        unauthorized = await connection.execute(
            """
            DELETE FROM cell_source_revision_cells
            WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
            """,
            {"tenant_id": tenant_id, "source_id": str(created.source_id)},
        )
        assert unauthorized.rowcount == 0
        unauthorized_cells = await connection.execute(
            """
            DELETE FROM cells
            WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
            """,
            {"tenant_id": tenant_id, "source_id": str(created.source_id)},
        )
        assert unauthorized_cells.rowcount == 0
    leaked = await _postgres_source_purge_inventory(
        store, tenant_id=tenant_id, source_id=created.source_id
    )
    assert leaked == before

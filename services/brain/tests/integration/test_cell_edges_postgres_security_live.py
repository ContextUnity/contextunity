"""Live PostgreSQL CellEdge evidence and rejection security tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    UuidCellEdgeEvidenceRef,
)

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


@pytest.mark.asyncio
async def test_postgres_cell_id_collision_cannot_cross_tenant_or_owner_authority(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"cell_authority_collision_{uuid4().hex}"
    store = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    cell_id = str(uuid4())
    try:
        await store.ensure_schema()
        await store.upsert_cell(
            tenant_id="tenant-a",
            user_id=None,
            cell_id=cell_id,
            cell_kind="concept",
            content="tenant-owned original",
            source_type="test",
            scope_path="project.edges",
            visibility="tenant",
        )

        with pytest.raises(BrainCellDataContractError):
            await store.upsert_cell(
                tenant_id="tenant-a",
                user_id="user-b",
                cell_id=cell_id,
                cell_kind="concept",
                content="same-tenant owner takeover",
                source_type="test",
                scope_path="project.edges",
                visibility="tenant",
            )
        with pytest.raises(BrainCellDataContractError):
            await store.upsert_cell(
                tenant_id="tenant-b",
                user_id=None,
                cell_id=cell_id,
                cell_kind="concept",
                content="cross-tenant takeover",
                source_type="test",
                scope_path="project.edges",
                visibility="tenant",
            )

        original = await store.get_cell(
            tenant_id="tenant-a",
            user_id=None,
            cell_id=cell_id,
        )
        assert original is not None
        assert original["content"] == "tenant-owned original"
    finally:
        await store.close()
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_postgres_evidence_lookup_is_tenant_scoped_and_non_oracular(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"cell_edge_evidence_{uuid4().hex}"
    store = PostgresBrainStore(dsn=brain_test_dsn, schema=schema, pool_min_size=1, pool_max_size=1)
    cell_id = str(uuid4())
    try:
        await store.ensure_schema()
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
            cell_kind="concept",
            content="evidence",
            source_type="test",
            scope_path="project.edges",
        )
        ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=cell_id)
        assert await store.validate_cell_edge_evidence(
            tenant_id="tenant-a",
            user_id=None,
            project_id=None,
            refs=(ref,),
        )
        assert not await store.validate_cell_edge_evidence(
            tenant_id="tenant-b",
            user_id=None,
            project_id=None,
            refs=(ref,),
        )
        assert not await store.validate_cell_edge_evidence(
            tenant_id="tenant-a",
            user_id=None,
            project_id=None,
            refs=(UuidCellEdgeEvidenceRef(kind="brain_synapse", id=cell_id),),
        )
    finally:
        await store.close()
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_postgres_cell_edge_rejection_udb_is_ref_only(brain_test_dsn: str) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"cell_edge_udb_{uuid4().hex}"
    store = PostgresBrainStore(dsn=brain_test_dsn, schema=schema, pool_min_size=1, pool_max_size=1)
    command_id = "019d4929-0ef1-7e00-9234-000000000001"
    try:
        await store.ensure_schema()
        reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
        await reporter.report_cell_edge_rejection(
            tenant_id="tenant-a",
            command_id=command_id,
            fault_code=CellEdgeFaultCode.INVALID_EVIDENCE_REF,
        )
        inspection = await AsyncConnection.connect(brain_test_dsn)
        try:
            _ = await inspection.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            cursor = await inspection.execute(
                "SELECT producer_id, operation_kind, fault_class, fault_code, comparison_key "
                "FROM debug_case_occurrences"
            )
            row = await cursor.fetchone()
        finally:
            await inspection.close()
        assert row is not None
        assert row[0:4] == (
            "brain:cell-edge",
            "cell_edge_mutation",
            "reference_fault",
            "invalid_evidence_ref",
        )
        assert command_id not in str(row[4])
    finally:
        await store.close()
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()

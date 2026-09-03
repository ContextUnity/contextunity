"""Canonical CellEdge public-surface regression tests."""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
)

from tests.integration.brain.postgres.support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _storage_create_input(*, command_id: UUID, source_id: UUID, target_id: UUID, weight: float) -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(
                command_id=command_id,
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=weight,
                evidence_refs=(),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )


@pytest.mark.asyncio
async def test_postgres_closed_pool_rejects_revision_without_mutation(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql
    from psycopg.rows import dict_row

    schema = f"cell_edge_closed_pool_{uuid4().hex}"
    source_id, target_id = uuid4(), uuid4()
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        for cell_id in (source_id, target_id):
            await store.upsert_cell(
                tenant_id="tenant-a",
                user_id="owner-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content="owner endpoint",
                source_type="test",
                scope_path="project.edges",
                visibility="private",
            )
        created = await store.create_cell_edges(
            tenant_id="tenant-a",
            user_id="owner-a",
            request=_storage_create_input(
                command_id=uuid4(),
                source_id=source_id,
                target_id=target_id,
                weight=0.5,
            ),
        )
        edge = created.items[0].edge
        assert edge is not None

        await store.close()
        result = await store.revise_cell_edges(
            tenant_id="tenant-a",
            user_id="owner-a",
            request=ReviseCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    ReviseCellEdgeMutation(
                        command_id=uuid4(),
                        edge_id=edge.edge_id,
                        expected_revision_id=edge.revision_id,
                        weight=0.75,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            ),
            allowed_relations=tuple(CellRelation),
        )

        assert result.decision == "rejected"
        fault = result.items[0].fault
        assert fault is not None
        assert fault.code is CellEdgeFaultCode.BACKEND_UNAVAILABLE

        admin = await AsyncConnection[dict[str, object]].connect(brain_test_dsn, row_factory=dict_row)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            cursor = await admin.execute(
                "SELECT e.edge_id::text, e.current_revision_id::text, r.revision_number, "
                "r.source_cell_id, r.target_cell_id, r.relation, r.weight, r.origin "
                "FROM cell_edges AS e "
                "JOIN cell_edge_revisions AS r "
                "ON (r.tenant_id, r.edge_id, r.revision_id) "
                "= (e.tenant_id, e.edge_id, e.current_revision_id) "
                "WHERE e.tenant_id = %s AND e.edge_id = %s",
                ("tenant-a", str(edge.edge_id)),
            )
            assert await cursor.fetchall() == [
                {
                    "edge_id": str(edge.edge_id),
                    "current_revision_id": str(edge.revision_id),
                    "revision_number": 1,
                    "source_cell_id": str(source_id),
                    "target_cell_id": str(target_id),
                    "relation": CellRelation.SUPPORTS.value,
                    "weight": 0.5,
                    "origin": "api",
                }
            ]
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_postgres_tenant_visible_cells_are_readable_but_not_mutable_by_other_user(
    brain_test_dsn: str,
) -> None:
    from psycopg.errors import InsufficientPrivilege

    schema = f"cell_edge_visibility_{uuid4().hex}"
    source_id = uuid4()
    target_id = uuid4()
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        await store.upsert_cell(
            tenant_id="tenant-a",
            user_id="user-a",
            cell_id=str(source_id),
            cell_kind="concept",
            content="tenant endpoint",
            source_type="test",
            scope_path="project.edges",
            visibility="tenant",
        )
        await store.upsert_cell(
            tenant_id="tenant-a",
            user_id="user-a",
            cell_id=str(target_id),
            cell_kind="concept",
            content="public endpoint",
            source_type="test",
            scope_path="project.edges",
            visibility="public",
        )

        visible_cells = await store.query_cells(
            tenant_id="tenant-a",
            user_id="user-b",
            limit=10,
        )
        assert {(str(row["id"]), row["visibility"]) for row in visible_cells} == {
            (str(source_id), "tenant"),
            (str(target_id), "public"),
        }
        source_cell = await store.get_cell(
            tenant_id="tenant-a",
            user_id="user-b",
            cell_id=str(source_id),
        )
        target_cell = await store.get_cell(
            tenant_id="tenant-a",
            user_id="user-b",
            cell_id=str(target_id),
        )
        assert source_cell is not None
        assert source_cell["visibility"] == "tenant"
        assert target_cell is not None
        assert target_cell["visibility"] == "public"

        result = await store.create_cell_edges(
            tenant_id="tenant-a",
            user_id="user-b",
            request=_storage_create_input(
                command_id=uuid4(),
                source_id=source_id,
                target_id=target_id,
                weight=0.5,
            ),
        )

        assert result.decision == "applied", result
        assert result.items[0].status == "created"
        async with await store.tenant_connection("tenant-a", user_id="user-b") as conn:
            with pytest.raises(InsufficientPrivilege):
                _ = await conn.execute(
                    "UPDATE cells SET content = 'hijacked' WHERE id = %s RETURNING id",
                    (str(source_id),),
                )


@pytest.mark.asyncio
async def test_postgres_private_cell_without_owner_is_not_visible_to_named_user(
    brain_test_dsn: str,
) -> None:
    schema = f"cell_private_null_owner_{uuid4().hex}"
    cell_id = uuid4()
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="unowned private cell",
            source_type="test",
            visibility="private",
        )

        async with await store.tenant_connection("tenant-a", user_id="named-user") as conn:
            cursor = await conn.execute("SELECT id FROM cells WHERE id = %s", (str(cell_id),))
            assert await cursor.fetchall() == []


@pytest.mark.asyncio
async def test_postgres_revise_closes_corrupt_persisted_relation(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"cell_edge_corrupt_relation_{uuid4().hex}"
    source_id = uuid4()
    target_id = uuid4()
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        for cell_id in (source_id, target_id):
            await store.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content="safe endpoint",
                source_type="test",
                scope_path="project.edges",
            )
        created = await store.create_cell_edges(
            tenant_id="tenant-a",
            user_id=None,
            request=_storage_create_input(
                command_id=uuid4(),
                source_id=source_id,
                target_id=target_id,
                weight=0.5,
            ),
        )
        edge = created.items[0].edge
        assert edge is not None

        admin = await AsyncConnection.connect(brain_test_dsn)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            _ = await admin.execute(
                "UPDATE cell_edge_revisions SET relation = 'BROKEN' WHERE tenant_id = %s AND edge_id = %s",
                ("tenant-a", str(edge.edge_id)),
            )
            await admin.commit()
        finally:
            await admin.close()

        revised = await store.revise_cell_edges(
            tenant_id="tenant-a",
            user_id=None,
            request=ReviseCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    ReviseCellEdgeMutation(
                        command_id=uuid4(),
                        edge_id=edge.edge_id,
                        expected_revision_id=edge.revision_id,
                        weight=0.75,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            ),
            allowed_relations=tuple(CellRelation),
        )

        assert revised.decision == "rejected"
        fault = revised.items[0].fault
        assert fault is not None
        assert fault.code is CellEdgeFaultCode.BACKEND_UNAVAILABLE


@pytest.mark.asyncio
async def test_postgres_concurrent_create_conflicts_remain_typed(
    brain_test_dsn: str,
) -> None:
    schema = f"cell_edge_concurrency_{uuid4().hex}"
    cell_ids = tuple(uuid4() for _ in range(4))
    async with migrated_postgres_store(brain_test_dsn, schema, pool_min_size=1, pool_max_size=4) as store:
        for cell_id in cell_ids:
            await store.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content="safe",
                source_type="test",
                scope_path="project.edges",
            )

        invalid_batch = await store.create_cell_edges(
            tenant_id="tenant-a",
            user_id=None,
            request=CreateCellEdgesInput(
                tenant_id="tenant-a",
                mutations=tuple(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=uuid4(),
                        target_cell_id=uuid4(),
                        relation=CellRelation.SUPPORTS,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    )
                    for _ in range(2)
                ),
            ),
        )
        assert [item.fault.code for item in invalid_batch.items if item.fault is not None] == [
            CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,
            CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,
        ]

        logical_results = await asyncio.gather(
            *(
                store.create_cell_edges(
                    tenant_id="tenant-a",
                    user_id=None,
                    request=_storage_create_input(
                        command_id=uuid4(),
                        source_id=cell_ids[0],
                        target_id=cell_ids[1],
                        weight=0.5,
                    ),
                )
                for _ in range(2)
            )
        )
        assert sorted(result.items[0].status for result in logical_results) == [
            "created",
            "no_change",
        ]

        command_id = uuid4()
        command_results = await asyncio.gather(
            store.create_cell_edges(
                tenant_id="tenant-a",
                user_id=None,
                request=_storage_create_input(
                    command_id=command_id,
                    source_id=cell_ids[2],
                    target_id=cell_ids[3],
                    weight=0.25,
                ),
            ),
            store.create_cell_edges(
                tenant_id="tenant-a",
                user_id=None,
                request=_storage_create_input(
                    command_id=command_id,
                    source_id=cell_ids[2],
                    target_id=cell_ids[3],
                    weight=0.75,
                ),
            ),
        )
        applied = [result for result in command_results if result.decision == "applied"]
        rejected = [result for result in command_results if result.decision == "rejected"]
        assert len(applied) == 1
        assert applied[0].items[0].status == "created"
        assert len(rejected) == 1
        fault = rejected[0].items[0].fault
        assert fault is not None
        assert fault.code is CellEdgeFaultCode.IDEMPOTENCY_CONFLICT


@pytest.mark.asyncio
async def test_postgres_exact_create_and_revise_replay_preserve_command_bytes(
    brain_test_dsn: str,
) -> None:
    schema = f"cell_edge_exact_replay_{uuid4().hex}"
    source_id, target_id = uuid4(), uuid4()
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        for cell_id in (source_id, target_id):
            await store.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content="safe endpoint",
                source_type="test",
                scope_path="project.edges",
            )
        create = _storage_create_input(
            command_id=uuid4(),
            source_id=source_id,
            target_id=target_id,
            weight=0.5,
        )
        created = await store.create_cell_edges(tenant_id="tenant-a", user_id=None, request=create)
        edge = created.items[0].edge
        assert edge is not None
        create_replay = await store.create_cell_edges(tenant_id="tenant-a", user_id=None, request=create)
        assert create_replay.items[0].status == "no_change"

        revise = ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=edge.edge_id,
                    expected_revision_id=edge.revision_id,
                    weight=0.75,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        )
        revised = await store.revise_cell_edges(
            tenant_id="tenant-a",
            user_id=None,
            request=revise,
            allowed_relations=tuple(CellRelation),
        )
        assert revised.items[0].status == "revised"
        revise_replay = await store.revise_cell_edges(
            tenant_id="tenant-a",
            user_id=None,
            request=revise,
            allowed_relations=tuple(CellRelation),
        )
        assert revise_replay.items[0].status == "no_change"

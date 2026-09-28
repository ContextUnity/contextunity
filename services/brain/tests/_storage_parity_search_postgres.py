"""Behavior-preserving SearchPostgresParity storage parity cases."""

from __future__ import annotations

import time

import pytest
from contextunity.core.search_cells import SearchScope
from psycopg import AsyncConnection, sql
from services.brain.tests._storage_parity_support import TENANT

from contextunity.brain.core.exceptions import BrainCellDataContractError, BrainValidationError
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.postgres import PostgresBrainStore


class SearchPostgresParityMixin:
    """Exercise live Postgres search through typed public storage contracts."""

    @pytest.mark.asyncio
    async def test_insert_then_text_search_finds_cell(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await postgres_store.upsert_cell(
            tenant_id=TENANT,
            cell_id=f"pg-search-{time.time_ns()}",
            content="Postgres canonical cells search proof",
            cell_kind="chunk",
            source_type="manual",
        )

        results = await postgres_store.hybrid_search(
            query_text="canonical cells search proof",
            query_vec=[0.0] * 768,
            tenant_id=TENANT,
        )

        assert len(results) >= 1
        assert any("canonical cells search proof" in r.node.content for r in results)

    @pytest.mark.asyncio
    async def test_source_and_private_visibility_filters_match_sqlite(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        marker = f"postgres visibility {time.time_ns()}"
        await postgres_store.upsert_cell(
            tenant_id=TENANT,
            user_id=None,
            cell_kind="documentation",
            content=marker,
            source_type="documentation",
            visibility="tenant",
        )
        await postgres_store.upsert_cell(
            tenant_id=TENANT,
            user_id="owner-a",
            cell_kind="chunk",
            content=marker,
            source_type="test",
            visibility="private",
        )
        await postgres_store.upsert_cell(
            tenant_id=TENANT,
            user_id="owner-a",
            cell_kind="concept",
            content=marker,
            source_type="manual",
            visibility="tenant",
        )

        public_results = await postgres_store.hybrid_search(
            query_text=marker,
            query_vec=[0.0] * 768,
            tenant_id=TENANT,
            cell_kinds=["documentation"],
            source_types=["documentation"],
        )
        private_without_owner = await postgres_store.hybrid_search(
            query_text=marker,
            query_vec=[0.0] * 768,
            tenant_id=TENANT,
            cell_kinds=["chunk"],
            source_types=["test"],
        )
        private_with_owner = await postgres_store.hybrid_search(
            query_text=marker,
            query_vec=[0.0] * 768,
            tenant_id=TENANT,
            user_id="owner-a",
            cell_kinds=["chunk"],
            source_types=["test"],
        )
        tenant_visible_to_other_user = await postgres_store.hybrid_search(
            query_text=marker,
            query_vec=[0.0] * 768,
            tenant_id=TENANT,
            user_id="owner-b",
            cell_kinds=["concept"],
            source_types=["manual"],
        )

        assert any(result.node.source_type == "documentation" for result in public_results)
        assert private_without_owner == []
        assert any(result.node.visibility == "private" for result in private_with_owner)
        assert any(result.node.visibility == "tenant" for result in tenant_visible_to_other_user)

    @pytest.mark.asyncio
    async def test_source_key_prefix_wildcards_are_literals_before_limit(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        marker = f"postgres literal source key prefix {time.time_ns()}"
        prefix = "source:current%_\\docs\\"
        for index in range(5):
            await postgres_store.upsert_cell(
                tenant_id=TENANT,
                cell_kind="documentation",
                content=f"{marker} {marker} {marker}",
                source_type="documentation",
                metadata={"source_key": f"source:current{index}x\\docs\\decoy{index}"},
            )
        wanted = await postgres_store.upsert_cell(
            tenant_id=TENANT,
            cell_kind="documentation",
            content=marker,
            source_type="documentation",
            metadata={"source_key": f"{prefix}guide.md"},
        )

        results = await postgres_store.hybrid_search(
            query_text=marker,
            query_vec=[0.0] * 768,
            tenant_id=TENANT,
            source_types=["documentation"],
            source_key_prefix=prefix,
            candidate_k=1,
            limit=1,
        )

        assert [result.node.id for result in results] == [wanted["id"]]

    @pytest.mark.asyncio
    async def test_tenant_required_for_cell_write(self, postgres_store: PostgresBrainStore) -> None:
        """Cell writes reject a missing tenant before persistence."""

        with pytest.raises(BrainValidationError, match="tenant_id"):
            await postgres_store.upsert_cell(
                tenant_id="",
                cell_id="pg-tenant-check",
                content="x",
                cell_kind="concept",
                source_type="manual",
            )

    @pytest.mark.asyncio
    async def test_corrupt_visibility_reaches_typed_search_projection_error(
        self, postgres_store: PostgresBrainStore, brain_test_dsn: str
    ) -> None:
        from contextunity.core.search_cells import SearchCellsMetadataFilter

        from contextunity.brain.search_cells import (
            BrainSearchCellsStore,
            SearchCellsStorageQuery,
        )

        cell = await postgres_store.upsert_cell(
            tenant_id="_doc",
            cell_kind="documentation",
            content="corrupt visibility marker",
            source_type="documentation",
            visibility="tenant",
        )
        owner = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await owner.execute(
                sql.SQL("SET search_path TO {}, public").format(
                    sql.Identifier(postgres_store.schema)
                )
            )
            _ = await owner.execute(
                "ALTER TABLE cells DROP CONSTRAINT IF EXISTS cells_visibility_check"
            )
            _ = await owner.execute(
                "UPDATE cells SET visibility = %s WHERE id = %s",
                ("internal", cell["id"]),
            )
            result = await owner.execute(
                "SELECT visibility FROM cells WHERE id = %s",
                (cell["id"],),
            )
            assert await result.fetchone() == ("internal",)
        finally:
            await owner.close()

        with pytest.raises(BrainCellDataContractError):
            await BrainSearchCellsStore(postgres_store).search_cells(
                query=SearchCellsStorageQuery(
                    query_text="corrupt visibility marker",
                    query_vector=tuple([0.0] * 768),
                    cell_kinds=("documentation",),
                    source_types=("documentation",),
                    metadata_filter=SearchCellsMetadataFilter(),
                    limit=1,
                ),
                authorized_scope=AuthorizedSearchScope(
                    tenant_id="_doc",
                    principal_id="test",
                    user_id=None,
                    effective_permissions=("brain:read", "docs:read"),
                    scope=SearchScope(mode="tenant"),
                ),
            )

        owner = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await owner.execute(
                sql.SQL("SET search_path TO {}, public").format(
                    sql.Identifier(postgres_store.schema)
                )
            )
            result = await owner.execute(
                "SELECT visibility FROM cells WHERE id = %s",
                (cell["id"],),
            )
            row = await result.fetchone()
            assert row is not None
            assert row == ("internal",)
        finally:
            await owner.close()

"""Bounded SearchParityMixin2 storage parity cases."""

from __future__ import annotations

import pytest
from contextunity.core.search_cells import SearchScope
from services.brain.tests._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
    AsyncRunner,
)

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite import SqliteBrainStore


class SearchParityMixin2:
    """Exercise SQLite search policy through typed public storage contracts."""

    def test_corrupt_visibility_reaches_typed_search_projection_error(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        from contextunity.core.search_cells import SearchCellsMetadataFilter

        from contextunity.brain.search_cells import (
            BrainSearchCellsStore,
            SearchCellsStorageQuery,
        )

        cell = run(
            sqlite_store.upsert_cell(
                tenant_id="_doc",
                cell_kind="documentation",
                content="corrupt visibility marker",
                source_type="documentation",
                visibility="tenant",
            )
        )
        with sqlite_store.get_sqlite_connection() as db:
            db.execute("PRAGMA ignore_check_constraints = ON")
            db.execute("UPDATE cells SET visibility = 'internal' WHERE id = ?", (cell["id"],))
            db.commit()

        with pytest.raises(BrainCellDataContractError):
            run(
                BrainSearchCellsStore(sqlite_store).search_cells(
                    query=SearchCellsStorageQuery(
                        query_text="corrupt visibility marker",
                        query_vector=(),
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
            )

    def test_corrupt_source_type_reaches_typed_search_projection_error(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        from contextunity.core.search_cells import SearchCellsMetadataFilter

        from contextunity.brain.search_cells import (
            BrainSearchCellsStore,
            SearchCellsStorageQuery,
        )

        cell = run(
            sqlite_store.upsert_cell(
                tenant_id="tenant-a",
                cell_kind="document",
                content="corrupt source type marker",
                source_type="manual",
            )
        )
        with sqlite_store.get_sqlite_connection() as db:
            db.execute("PRAGMA ignore_check_constraints = ON")
            db.execute("UPDATE cells SET source_type = '' WHERE id = ?", (cell["id"],))
            db.commit()

        with pytest.raises(BrainCellDataContractError):
            run(
                BrainSearchCellsStore(sqlite_store).search_cells(
                    query=SearchCellsStorageQuery(
                        query_text="corrupt source type marker",
                        query_vector=(),
                        cell_kinds=("document",),
                        source_types=(),
                        metadata_filter=SearchCellsMetadataFilter(),
                        limit=1,
                    ),
                    authorized_scope=AuthorizedSearchScope(
                        tenant_id="tenant-a",
                        principal_id="test",
                        user_id=None,
                        effective_permissions=("brain:read",),
                        scope=SearchScope(mode="tenant"),
                    ),
                )
            )

    def test_search_excludes_other_tenant(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                cell_id="cell-secret",
                content="classified findings",
                cell_kind="chunk",
                source_type="manual",
            )
        )

        results = run(
            sqlite_store.hybrid_search(
                query_text="classified findings",
                query_vec=[],
                tenant_id=OTHER_TENANT,
            )
        )
        assert results == []

    def test_search_scope_filter_matches_ltree_descendants_literally(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        from contextunity.brain.storage.postgres.models import ScopePath

        for cell_id, scope_path in (
            ("cell-scope-good", "acme.a_b.step"),
            ("cell-scope-bad", "acme.axb.step"),
        ):
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_id=cell_id,
                    content="scoped parity marker",
                    cell_kind="chunk",
                    source_type="manual",
                    scope_path=scope_path,
                )
            )

        results = run(
            sqlite_store.hybrid_search(
                query_text="scoped parity marker",
                query_vec=[],
                tenant_id=TENANT,
                scope=ScopePath(path="acme.a_b"),
            )
        )

        assert [result.node.id for result in results] == ["cell-scope-good"]

    def test_search_enforces_source_and_private_visibility_filters(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                user_id=None,
                cell_kind="chunk",
                content="canonical visibility marker",
                source_type="documentation",
                visibility="tenant",
            )
        )
        run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                user_id="owner-a",
                cell_kind="chunk",
                content="canonical visibility marker",
                source_type="test",
                visibility="private",
            )
        )
        run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                user_id="owner-a",
                cell_kind="concept",
                content="canonical visibility marker",
                source_type="manual",
                visibility="tenant",
            )
        )

        public_results = run(
            sqlite_store.hybrid_search(
                query_text="canonical visibility marker",
                query_vec=[],
                tenant_id=TENANT,
                source_types=["documentation"],
            )
        )
        private_without_owner = run(
            sqlite_store.hybrid_search(
                query_text="canonical visibility marker",
                query_vec=[],
                tenant_id=TENANT,
                source_types=["test"],
            )
        )
        private_with_owner = run(
            sqlite_store.hybrid_search(
                query_text="canonical visibility marker",
                query_vec=[],
                tenant_id=TENANT,
                user_id="owner-a",
                source_types=["test"],
            )
        )
        tenant_visible_to_other_user = run(
            sqlite_store.hybrid_search(
                query_text="canonical visibility marker",
                query_vec=[],
                tenant_id=TENANT,
                user_id="owner-b",
                cell_kinds=["concept"],
                source_types=["manual"],
            )
        )

        assert len(public_results) == 1
        assert public_results[0].node.source_type == "documentation"
        assert private_without_owner == []
        assert len(private_with_owner) == 1
        assert private_with_owner[0].node.visibility == "private"
        assert any(result.node.visibility == "tenant" for result in tenant_visible_to_other_user)

    def test_search_applies_metadata_filter_before_limit(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        for _ in range(5):
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_kind="chunk",
                    content="shared metadata ranking marker",
                    source_type="documentation",
                    metadata={"service": "other"},
                )
            )
        wanted = run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                cell_kind="documentation",
                content="shared metadata ranking marker",
                source_type="documentation",
                metadata={"service": "contextunity.docs"},
            )
        )

        results = run(
            sqlite_store.hybrid_search(
                query_text="shared metadata ranking marker",
                query_vec=[],
                tenant_id=TENANT,
                source_types=["documentation"],
                metadata_filter={"service": "contextunity.docs"},
                limit=1,
            )
        )

        assert [result.node.id for result in results] == [wanted["id"]]

    def test_search_applies_source_key_prefix_before_limit(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        for index in range(5):
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_kind="documentation",
                    content="shared workspace ranking marker",
                    source_type="documentation",
                    metadata={"source_key": f"source:foreign:{index}"},
                )
            )
        wanted = run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                cell_kind="documentation",
                content="shared workspace ranking marker",
                source_type="documentation",
                metadata={"source_key": "source:current:docs/guide.md"},
            )
        )

        results = run(
            sqlite_store.hybrid_search(
                query_text="shared workspace ranking marker",
                query_vec=[],
                tenant_id=TENANT,
                source_types=["documentation"],
                source_key_prefix="source:current:",
                limit=1,
            )
        )

        assert [result.node.id for result in results] == [wanted["id"]]

    def test_search_treats_source_key_prefix_wildcards_as_literals_before_limit(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        marker = "literal source key prefix marker"
        prefix = "source:current%_\\docs\\"
        for index in range(5):
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_kind="documentation",
                    content=f"{marker} {marker} {marker}",
                    source_type="documentation",
                    metadata={"source_key": f"source:current{index}x\\docs\\decoy{index}"},
                )
            )
        wanted = run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                cell_kind="documentation",
                content=marker,
                source_type="documentation",
                metadata={"source_key": f"{prefix}guide.md"},
            )
        )

        results = run(
            sqlite_store.hybrid_search(
                query_text=marker,
                query_vec=[],
                tenant_id=TENANT,
                source_types=["documentation"],
                source_key_prefix=prefix,
                candidate_k=1,
                limit=1,
            )
        )

        assert [result.node.id for result in results] == [wanted["id"]]

    def test_search_all_kinds_by_default_and_explicit_kind_filter(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        """The public default searches every kind; callers may narrow explicitly."""
        run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                cell_id="concept-1",
                content="unsearchable concept node",
                cell_kind="concept",
                source_type="manual",
            )
        )

        results = run(
            sqlite_store.hybrid_search(
                query_text="unsearchable concept",
                query_vec=[],
                tenant_id=TENANT,
            )
        )
        chunks_only = run(
            sqlite_store.hybrid_search(
                query_text="unsearchable concept",
                query_vec=[],
                tenant_id=TENANT,
                cell_kinds=["chunk"],
            )
        )
        assert [result.node.id for result in results] == ["concept-1"]
        assert chunks_only == []

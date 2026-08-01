"""Bounded SearchParityMixin1 storage parity cases."""

from __future__ import annotations

import pytest
from contextunity.core.search_cells import SearchScope

from contextunity.brain.search_cells import AuthorizedSearchScope

from ._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
)


class SearchParityMixin1:
    """Insert a canonical Cell, then find it through internal hybrid search."""

    def test_insert_then_text_search_finds_cell(self, sqlite_store, run):
        run(
            sqlite_store.upsert_cell(
                tenant_id=TENANT,
                cell_id="cell-1",
                cell_kind="chunk",
                content="The quick brown fox jumps over the lazy dog",
                source_type="manual",
            )
        )

        results = run(
            sqlite_store.hybrid_search(
                query_text="quick brown fox",
                query_vec=[],
                tenant_id=TENANT,
            )
        )

        assert len(results) == 1
        assert results[0].node.id == "cell-1"
        assert "quick brown fox" in results[0].node.content

    def test_vector_search_backfills_filtered_global_candidates(self, sqlite_store, run):
        from contextunity.brain.storage.sqlite.codecs import vec_to_bytes

        if not sqlite_store.has_sqlite_vec():
            pytest.skip("sqlite-vec unavailable")

        def _insert_vector(cell_id: str, tenant_id: str, vector: list[float]) -> None:
            run(
                sqlite_store.upsert_cell(
                    tenant_id=tenant_id,
                    cell_id=cell_id,
                    cell_kind="chunk",
                    content=f"{cell_id} vector",
                    source_type="manual",
                )
            )
            with sqlite_store._get_connection() as db:
                db.execute(
                    "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
                    (cell_id, vec_to_bytes(vector)),
                )
                db.commit()

        for index in range(3):
            _insert_vector(f"foreign-{index}", OTHER_TENANT, [0.0] * 8)
        _insert_vector("authorized-vector", TENANT, [0.1] * 8)

        results = run(
            sqlite_store.hybrid_search(
                query_text="no text match",
                query_vec=[0.0] * 8,
                tenant_id=TENANT,
                candidate_k=2,
                limit=1,
            )
        )

        assert [result.node.id for result in results] == ["authorized-vector"]

    def test_vector_search_applies_explicit_cell_kind_filter(self, sqlite_store, run):
        from contextunity.brain.storage.sqlite.codecs import vec_to_bytes

        if not sqlite_store.has_sqlite_vec():
            pytest.skip("sqlite-vec unavailable")

        for cell_id, cell_kind, distance in (
            ("concept-vector", "concept", 0.0),
            ("documentation-vector", "documentation", 0.1),
        ):
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_id=cell_id,
                    cell_kind=cell_kind,
                    content=f"{cell_id} content",
                    source_type="documentation",
                )
            )
            with sqlite_store._get_connection() as db:
                db.execute(
                    "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
                    (cell_id, vec_to_bytes([distance] * 8)),
                )
                db.commit()

        results = run(
            sqlite_store.hybrid_search(
                query_text="no text match",
                query_vec=[0.0] * 8,
                tenant_id=TENANT,
                cell_kinds=["documentation"],
                candidate_k=1,
                limit=1,
            )
        )

        assert [result.node.id for result in results] == ["documentation-vector"]

    def test_text_search_orders_relevance_with_stable_ties(self, sqlite_store, run):
        for cell_id, content, _title in (
            ("z-body", "needle in body", None),
            ("b-exact", "other", "needle"),
            ("a-exact", "other", "needle"),
            ("m-title", "other", "needle guide"),
        ):
            run(
                sqlite_store.upsert_cell(
                    tenant_id=TENANT,
                    cell_id=cell_id,
                    content=content,
                    cell_kind="chunk",
                    source_type="manual",
                )
            )
        with sqlite_store.get_sqlite_connection() as db:
            for cell_id, _, title in (
                ("b-exact", "other", "needle"),
                ("a-exact", "other", "needle"),
                ("m-title", "other", "needle guide"),
            ):
                _ = db.execute(
                    "UPDATE cells SET title = ? WHERE tenant_id = ? AND id = ?",
                    (title, TENANT, cell_id),
                )
            db.commit()

        results = run(
            sqlite_store.hybrid_search(
                query_text="needle",
                query_vec=[],
                tenant_id=TENANT,
                limit=4,
            )
        )

        assert [result.node.id for result in results] == [
            "a-exact",
            "b-exact",
            "m-title",
            "z-body",
        ]

    def test_documentation_default_visibility_round_trips_through_search_cells(
        self, sqlite_store, run
    ):
        from contextunity.core.documentation import DEFAULT_VISIBILITY
        from contextunity.core.search_cells import SearchCellsMetadataFilter

        from contextunity.brain.search_cells import (
            BrainSearchCellsStore,
            SearchCellsStorageQuery,
        )

        run(
            sqlite_store.upsert_cell(
                tenant_id="_doc",
                cell_kind="documentation",
                content="canonical documentation visibility marker",
                source_type="documentation",
                visibility=DEFAULT_VISIBILITY,
            )
        )
        cells = run(
            BrainSearchCellsStore(sqlite_store).search_cells(
                query=SearchCellsStorageQuery(
                    query_text="canonical documentation visibility marker",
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

        assert cells[0].visibility == "tenant"

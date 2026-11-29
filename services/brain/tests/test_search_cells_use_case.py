"""Brain-private canonical SearchCells use-case tests."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

import pytest
from contextunity.core.auth_posture import AuthRuntimePosture
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.search_cells import SearchCell, SearchCellsRequest


class _Store:
    def __init__(self, *, cell_tenant_id: str = "tenant-a") -> None:
        self.calls = 0
        self.cell_tenant_id = cell_tenant_id
        self.queries: list[object] = []

    async def search_cells(self, *, query: object, authorized_scope: object):
        del authorized_scope
        self.calls += 1
        self.queries.append(query)
        return (
            SearchCell(
                id="cell-1",
                tenant_id=self.cell_tenant_id,
                cell_kind="fact",
                content="bounded",
                score=0.9,
                source_type="manual",
            ),
        )


class _Embedder:
    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, query_text: str):
        from contextunity.brain.search_cells import SearchEmbeddingResult

        del query_text
        self.calls += 1
        return SearchEmbeddingResult(vector=(0.1, 0.2), ranking_mode="semantic")


class _Bulkhead:
    def __init__(self) -> None:
        self.calls = 0

    @asynccontextmanager
    async def acquire(self, tenant_id: str):
        del tenant_id
        self.calls += 1
        yield


def _request(
    *, tenant_id: str = "tenant-a", scope: dict[str, object] | None = None
) -> SearchCellsRequest:
    return SearchCellsRequest.model_validate(
        {
            "tenant_id": tenant_id,
            "query_text": "query",
            "scope": scope or {"mode": "tenant"},
        }
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tenant_id", "permissions", "scope", "source_types", "error_type"),
    (
        ("tenant-a", (), {"mode": "tenant"}, (), "permission"),
        ("_test", ("brain:read",), {"mode": "tenant"}, (), "permission"),
        (
            "_doc",
            ("brain:read",),
            {"mode": "tenant"},
            ("documentation",),
            "permission",
        ),
        (
            "tenant-a",
            ("brain:read",),
            {"mode": "descendants", "path": "system", "max_depth": 9},
            (),
            "invalid",
        ),
    ),
)
async def test_authority_rejections_precede_gate_and_io(
    tenant_id: str,
    permissions: tuple[str, ...],
    scope: dict[str, object],
    source_types: tuple[str, ...],
    error_type: str,
) -> None:
    from contextunity.brain.search_cells import (
        InvalidSearchRequest,
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsUseCase,
        SearchPermissionDenied,
    )

    store, embedder, bulkhead = _Store(), _Embedder(), _Bulkhead()
    use_case = SearchCellsUseCase(
        store=store,
        embedder=embedder,
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=False,
            max_descendant_depth=8,
            runtime_posture=AuthRuntimePosture.PRODUCTION_SHIELD,
        ),
    )
    request = _request(tenant_id=tenant_id, scope=scope).model_copy(
        update={"source_types": source_types}
    )
    authority = SearchCellsAuthority(
        tenant_id=tenant_id,
        principal_id="principal",
        user_id=None,
        effective_permissions=permissions,
    )

    expected = SearchPermissionDenied if error_type == "permission" else InvalidSearchRequest
    with pytest.raises(expected):
        await use_case.execute(authority, request)

    assert (store.calls, embedder.calls, bulkhead.calls) == (0, 0, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("cell_kinds", [(), ("chunk",), ("documentation", "chunk")])
async def test_doc_tenant_requires_exact_documentation_kind(cell_kinds: tuple[str, ...]) -> None:
    from contextunity.brain.search_cells import (
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsUseCase,
        SearchPermissionDenied,
    )

    store, embedder, bulkhead = _Store(), _Embedder(), _Bulkhead()
    use_case = SearchCellsUseCase(
        store=store,
        embedder=embedder,
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=False,
            runtime_posture=AuthRuntimePosture.PRODUCTION_SHIELD,
        ),
    )
    request = _request(tenant_id="_doc").model_copy(
        update={"cell_kinds": cell_kinds, "source_types": ("documentation",)}
    )

    with pytest.raises(SearchPermissionDenied, match="documentation_kind_required"):
        await use_case.execute(
            SearchCellsAuthority(
                tenant_id="_doc",
                principal_id="operator",
                user_id=None,
                effective_permissions=("brain:read", "docs:read"),
            ),
            request,
        )

    assert (store.calls, embedder.calls, bulkhead.calls) == (0, 0, 0)


@pytest.mark.asyncio
async def test_gate_off_precedes_bulkhead_embedder_and_storage() -> None:
    from contextunity.brain.search_cells import (
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsUseCase,
    )

    store, embedder, bulkhead = _Store(), _Embedder(), _Bulkhead()
    use_case = SearchCellsUseCase(
        store=store,
        embedder=embedder,
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=False,
            runtime_posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
        ),
    )

    result = await use_case.execute(
        SearchCellsAuthority(
            tenant_id="tenant-a",
            principal_id="principal",
            user_id=None,
            effective_permissions=("brain:read",),
        ),
        _request(),
    )

    assert result.summary.decision == "gate_off"
    assert (store.calls, embedder.calls, bulkhead.calls) == (0, 0, 0)


@pytest.mark.asyncio
async def test_applied_result_uses_one_authorized_storage_call() -> None:
    from contextunity.brain.search_cells import (
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsUseCase,
    )

    store, embedder, bulkhead = _Store(), _Embedder(), _Bulkhead()
    use_case = SearchCellsUseCase(
        store=store,
        embedder=embedder,
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=True,
            runtime_posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
        ),
    )

    result = await use_case.execute(
        SearchCellsAuthority(
            tenant_id="tenant-a",
            principal_id="principal",
            user_id=None,
            effective_permissions=("brain:read",),
        ),
        _request().model_copy(update={"cell_kinds": ("fact", "summary")}),
    )

    from contextunity.brain.search_cells import SearchCellsStorageQuery

    assert tuple(cell.id for cell in result.require_applied()) == ("cell-1",)
    assert (store.calls, embedder.calls, bulkhead.calls) == (1, 1, 1)
    assert isinstance(store.queries[0], SearchCellsStorageQuery)
    assert store.queries[0].cell_kinds == ("fact", "summary")


@pytest.mark.asyncio
async def test_keyword_strategy_bypasses_embedding_and_vector_query() -> None:
    """Keyword retrieval keeps the authorized storage call but has no vector input."""
    from contextunity.brain.search_cells import (
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsStorageQuery,
        SearchCellsUseCase,
    )

    store, embedder, bulkhead = _Store(), _Embedder(), _Bulkhead()
    use_case = SearchCellsUseCase(
        store=store,
        embedder=embedder,
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=True,
            runtime_posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
        ),
    )

    result = await use_case.execute(
        SearchCellsAuthority(
            tenant_id="tenant-a",
            principal_id="principal",
            user_id=None,
            effective_permissions=("brain:read",),
        ),
        _request().model_copy(update={"retrieval_strategy": "keyword"}),
    )

    assert result.summary.ranking_mode == "lexical"
    assert result.summary.degraded_reason == "keyword_strategy"
    assert (store.calls, embedder.calls, bulkhead.calls) == (1, 0, 1)
    assert isinstance(store.queries[0], SearchCellsStorageQuery)
    assert store.queries[0].retrieval_strategy == "keyword"
    assert store.queries[0].query_vector == ()


@pytest.mark.asyncio
async def test_cross_tenant_storage_result_fails_closed() -> None:
    from contextunity.brain.search_cells import (
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsUseCase,
        SearchPermissionDenied,
    )

    store = _Store(cell_tenant_id="tenant-b")
    embedder, bulkhead = _Embedder(), _Bulkhead()
    use_case = SearchCellsUseCase(
        store=store,
        embedder=embedder,
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=True,
            runtime_posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
        ),
    )

    with pytest.raises(SearchPermissionDenied, match="cross_tenant"):
        await use_case.execute(
            SearchCellsAuthority(
                tenant_id="tenant-a",
                principal_id="principal",
                user_id=None,
                effective_permissions=("brain:read",),
            ),
            _request(),
        )

    assert (store.calls, embedder.calls, bulkhead.calls) == (1, 1, 1)


@pytest.mark.asyncio
async def test_use_case_retains_current_replacement_after_saturated_candidate_window(
    tmp_path: Path,
) -> None:
    from contextunity.brain.search_cells import (
        BrainSearchCellsStore,
        SearchCellsAuthority,
        SearchCellsPolicySettings,
        SearchCellsUseCase,
    )
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    query_text = "scope currentness marker"
    store = SqliteBrainStore(db_path=str(tmp_path / "currentness.sqlite3"), vector_dim=8)
    subject = CellSourceSubject(tenant_id="tenant-a")
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    source = CellSourceRef(
        source_key="candidate-window-currentness",
        source_uri="source://candidate-window-currentness",
        kind="knowledge",
    )
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="system.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=tuple(
                CellSourceRecord(
                    record_key=f"stale-{index:03d}",
                    search_text=f"{query_text} stale {index}",
                    title=query_text,
                    payload={"filename": query_text},
                )
                for index in range(101)
            ),
        ),
        producer_source_type="manual",
    )
    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="system.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="current",
                    search_text=f"{query_text} current",
                    title="currentness.txt",
                    payload={"filename": "currentness.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    use_case = SearchCellsUseCase(
        store=BrainSearchCellsStore(store),
        embedder=_Embedder(),
        bulkhead=_Bulkhead(),
        settings=SearchCellsPolicySettings(
            enabled=True,
            max_descendant_depth=8,
            runtime_posture=AuthRuntimePosture.LOCAL_NO_SHIELD,
        ),
    )

    result = await use_case.execute(
        SearchCellsAuthority(
            tenant_id="tenant-a",
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
        ),
        _request().model_copy(
            update={"query_text": query_text, "limit": 1, "retrieval_strategy": "keyword"}
        ),
    )

    assert replaced.outcome == "replaced"
    assert [cell.content for cell in result.require_applied()] == [f"{query_text} current"]
    await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("retrieval_strategy", "ranking_mode", "limit", "expected_window"),
    (
        ("keyword", "lexical", 1, 1),
        ("keyword", "lexical", 100, 100),
        ("semantic", "semantic", 1, 100),
        ("semantic", "lexical", 1, 100),
    ),
)
async def test_storage_window_is_bounded_only_for_keyword_ranking(
    retrieval_strategy: Literal["keyword", "semantic"],
    ranking_mode: Literal["lexical", "semantic"],
    limit: int,
    expected_window: int,
) -> None:

    from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchScope

    from contextunity.brain.search_cells import BrainSearchCellsStore
    from contextunity.brain.search_cells_contracts import (
        AuthorizedSearchScope,
        SearchCellsStorageQuery,
    )
    from contextunity.brain.storage.postgres.models import CellSearchResult

    class _Storage:
        def __init__(self) -> None:
            self.kwargs: dict[str, object] = {}

        async def hybrid_search(self, **kwargs: object) -> list[CellSearchResult]:
            self.kwargs = kwargs
            return []

    storage = _Storage()
    await BrainSearchCellsStore(storage).search_cells(
        query=SearchCellsStorageQuery(
            query_text="window marker",
            query_vector=(0.1,),
            ranking_mode=ranking_mode,
            cell_kinds=(),
            source_types=(),
            metadata_filter=SearchCellsMetadataFilter(),
            limit=limit,
            retrieval_strategy=retrieval_strategy,
        ),
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
    )

    assert storage.kwargs["candidate_k"] == expected_window
    assert storage.kwargs["limit"] == expected_window

"""Independent real-gRPC SQLite seam for ``BrainService.RetrieveContext`` evidence.

The scenarios deliberately cross the generated SDK/stub, authorization
interceptor, production servicer, and SQLite store.  They do not mock
any collaborator at that boundary.
"""

from __future__ import annotations

import json

import pytest
from contextunity.brain.search_cells import SearchCellsAuthority, SearchCellsUseCase
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import SearchScope
from contextunity.core.context_retrieval import RetrieveContextBudget, RetrieveContextRequest
from contextunity.core.engrams import EngramRecord
from contextunity.core.search_cells import SearchCellsRequest, SearchCellsResult

from services.brain.tests.engram_evidence_test_support import TENANT_ID
from tests.integration_inproc.brain.retrieve_context_support import (
    context_request,
    retrieval_harness,
    retrieve,
    seed_parent,
    servable_view,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def test_retrieve_context_prefers_valid_view_and_falls_back_only_for_valid_parent() -> None:
    """Guarantee: a valid View is compact output; an absent View uses only its valid Markdown.

    Sensitivity: forcing Markdown despite a persisted valid View, or treating an
    absent View as an authorization failure, changes the asserted item kinds.
    """
    async with retrieval_harness() as harness:
        viewed = await seed_parent(harness, markdown="# V\n" * 80)
        fallback = await seed_parent(harness, markdown="# fallback parent")
        await harness.storage.put_engram_view(tenant_id=TENANT_ID, parent=viewed, view=servable_view(viewed))
        result = await retrieve(harness)

    assert result.decision == "applied"
    assert {item.kind for item in result.items} == {"view", "markdown"}
    assert any(item.kind == "view" and item.engram_id == viewed.engram_id for item in result.items)
    assert any(item.kind == "markdown" and item.engram_id == fallback.engram_id for item in result.items)


@pytest.mark.parametrize("repeat_fallback", [False, True], ids=["one-fallback", "sensitivity-second-fallback"])
async def test_retrieve_context_executes_at_most_one_fallback(
    monkeypatch: pytest.MonkeyPatch, repeat_fallback: bool
) -> None:
    """Observe real searches and reject a deliberate second semantic fallback."""
    execute = SearchCellsUseCase.execute
    searches: list[str] = []

    async def observe_search(
        use_case: SearchCellsUseCase, authority: SearchCellsAuthority, request: SearchCellsRequest
    ) -> SearchCellsResult:
        searches.append(request.retrieval_strategy)
        result = await execute(use_case, authority, request)
        if repeat_fallback and request.retrieval_strategy == "semantic":
            searches.append(request.retrieval_strategy)
            await execute(use_case, authority, request)
        return result

    monkeypatch.setattr(SearchCellsUseCase, "execute", observe_search)
    request = RetrieveContextRequest(
        query_text="unmatched fallback query", scope=SearchScope(mode="tenant"), budget=RetrieveContextBudget()
    )
    async with retrieval_harness() as harness:
        result = await retrieve(harness, request)
    assert result.items == () and result.facts == ()
    assert result.decision == "applied"
    assert result.explanation.model_dump(mode="json") == {
        "outcome": "no_evidence",
        "source": "graph_then_vector",
        "fallback": "vector_once",
        "matched_ref_count": 0,
    }
    one_fallback = searches == ["keyword", "semantic"]
    assert one_fallback is not repeat_fallback, "one semantic fallback is the hard maximum"


def _persisted_revision(store: SqliteBrainStore, parent: EngramRecord) -> tuple[object, ...]:
    with store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT markdown, content_hash, source_hash FROM engram_revisions "
            "WHERE tenant_id = ? AND engram_id = ? AND revision = ?",
            (TENANT_ID, str(parent.engram_id), parent.revision),
        ).fetchone()
    assert row is not None
    return tuple(row)


async def test_retrieve_context_packs_utf8_canonical_exact_and_over_cap() -> None:
    """Guarantee: UTF-8 canonical bytes, including Unicode and escapes, are a hard cap.

    Sensitivity: the exact/over-cap item result depends on canonical UTF-8
    byte counts.
    """
    markdown = '# café \\\\ quoted "value"\n' * 120
    async with retrieval_harness() as harness:
        store = harness.storage
        parent = await seed_parent(harness, markdown=markdown)
        revision = (markdown, parent.content_hash, parent.source_hash)
        assert _persisted_revision(store, parent) == revision

        full = await retrieve(harness)
        assert _persisted_revision(store, parent) == revision
        payload = {
            "items": [item.model_dump(mode="json") for item in full.items],
            "facts": [fact.model_dump(mode="json") for fact in full.facts],
        }
        exact = len(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())
        assert exact >= 1024
        exact_result = await retrieve(harness, context_request(byte_cap=exact))
        assert _persisted_revision(store, parent) == revision
        over_result = await retrieve(harness, context_request(byte_cap=exact - 1))
        assert _persisted_revision(store, parent) == revision

    assert exact_result.items == full.items
    assert over_result.items == ()
    assert over_result.explanation.outcome == "degraded"


async def test_retrieve_context_uses_markdown_for_an_unservable_persisted_view() -> None:
    """Guarantee: a corrupt or unservable derived View cannot suppress its valid parent.

    Sensitivity: accepting a `fidelity_failed` View changes the observed kind
    from Markdown to View; removing fallback leaves the parent absent.
    """
    async with retrieval_harness() as harness:
        parent = await seed_parent(harness, markdown="# stable parent\n" * 80)
        unservable = servable_view(parent).model_copy(update={"status": "fidelity_failed", "pin_state": "pin_degraded"})
        unservable = unservable.model_copy(update={"content_hash": unservable.canonical_digest()})
        await harness.storage.put_engram_view(tenant_id=TENANT_ID, parent=parent, view=unservable)
        result = await retrieve(harness)

    item = next(item for item in result.items if item.engram_id == parent.engram_id)
    assert item.kind == "markdown"
    assert item.text == parent.markdown.strip()


async def test_retrieve_context_projects_facts_from_metadata_not_raw_cell_content() -> None:
    """Guarantee: fact results contain only the explicit metadata projection.

    Sensitivity: the public result projects `fact_key` and `fact_value`; raw
    cell content would expose the sentinel.
    """
    sentinel = "RAW-CELL-CONTENT-MUST-NOT-LEAK"
    async with retrieval_harness() as harness:
        await harness.storage.upsert_cell(
            tenant_id=TENANT_ID,
            cell_kind="fact",
            content=f"operator-approved source material {sentinel}",
            metadata={"fact_key": "status", "fact_value": "café\\value"},
        )
        result = await retrieve(harness)

    assert [(fact.key, fact.value) for fact in result.facts] == [("status", "café\\value")]
    assert sentinel not in result.model_dump_json()


async def test_retrieve_context_falls_back_when_persisted_view_digest_is_corrupt() -> None:
    """Guarantee: corrupted persisted derived data is not served as context.

    Sensitivity: the View digest selects the authorized parent Markdown when
    the persisted View is corrupt.
    """
    async with retrieval_harness() as harness:
        parent = await seed_parent(harness, markdown="# corrupt fallback\n" * 80)
        await harness.storage.put_engram_view(tenant_id=TENANT_ID, parent=parent, view=servable_view(parent))
        with harness.storage.get_sqlite_connection() as db:
            db.execute(
                "UPDATE engram_view_indexes SET content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
                ("f" * 64, TENANT_ID, str(parent.engram_id)),
            )
        result = await retrieve(harness)

    item = next(item for item in result.items if item.engram_id == parent.engram_id)
    assert item.kind == "markdown"

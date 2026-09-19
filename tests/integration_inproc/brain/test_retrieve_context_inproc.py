"""Independent real-gRPC SQLite seam for ``BrainService.RetrieveContext``.

The scenarios deliberately cross the generated SDK/stub, authorization
interceptor, production servicer, and durable SQLite store.  They do not mock
any collaborator at that boundary.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import CellEdgesConfig, EngramsConfig
from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
from contextunity.brain.search_cells import SearchCellsAuthority, SearchCellsUseCase
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import RPC_PERMISSION_MAP, BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, SearchScope, brain_pb2_grpc, contextunit_pb2
from contextunity.core.context_retrieval import RetrieveContextBudget, RetrieveContextRequest
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramRecord
from contextunity.core.permissions import Permissions
from contextunity.core.sdk import BrainClient
from contextunity.core.search_cells import SearchCellsRequest, SearchCellsResult
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ProjectBound, TokenBuilder

from tests.integration.brain.engram_test_support import (
    PLATFORM_SECRET,
    TENANT_ID,
    USER_ID,
    advance_source_cell,
    engram_config,
    source_cell,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def retrieve_config() -> Generator[BrainConfig, None, None]:
    config = engram_config()
    config.cell_edges = CellEdgesConfig(enabled=True)
    config.engrams = EngramsConfig(enabled=True)
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _token(*permissions: str, tenant_id: str = TENANT_ID, user_id: str = USER_ID):
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
    )


@asynccontextmanager
async def _server(store: SqliteBrainStore, config: BrainConfig) -> AsyncGenerator[str, None]:
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(store), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


def _request(*, byte_cap: int = 65_536, scope: SearchScope | None = None) -> RetrieveContextRequest:
    return RetrieveContextRequest(
        query_text="operator-approved source material",
        scope=scope or SearchScope(mode="tenant"),
        budget=RetrieveContextBudget(
            max_keyword_cells=10,
            max_semantic_cells=0,
            max_engrams=5,
            max_graph_hops=1,
            max_facts=5,
            max_context_bytes=byte_cap,
        ),
    )


async def _seed_parent(store: SqliteBrainStore, host: str, *, markdown: str) -> EngramRecord:
    source = await source_cell(store, scope_path="tenant.docs")
    async with BrainClient(
        host=host,
        token=_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        tenant_id=TENANT_ID,
        auth_backend=HmacBackend("platform", PLATFORM_SECRET),
    ) as writer:
        return await writer.curate_engram(
            EngramCommand(
                operation_id=uuid4(),
                markdown=markdown,
                kind=EngramKind.RUNBOOK,
                linked_cell_ids=(source.cell_id,),
                evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=source.cell_id),),
                submitted_confidence=0.8,
            )
        )


@pytest.mark.asyncio
async def test_retrieve_context_prefers_valid_view_and_falls_back_only_for_valid_parent(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: a valid View is compact output; an absent View uses only its valid Markdown.

    Sensitivity: forcing Markdown despite a persisted valid View, or treating an
    absent View as an authorization failure, changes the asserted item kinds.
    """
    store = SqliteBrainStore(str(tmp_path / "retrieve.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        viewed = await _seed_parent(store, host, markdown="# V\n" * 80)
        fallback = await _seed_parent(store, host, markdown="# fallback parent")
        view = build_engram_view(
            viewed,
            EngramViewPolicySettings(
                enabled=True,
                structured_codec_enabled=False,
                max_index_bytes=65_536,
                max_sections=16,
                minimum_savings_percent=0,
                max_fidelity_delta=100,
            ),
        )
        assert view is not None
        await store.put_engram_view(tenant_id=TENANT_ID, parent=viewed, view=view)
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            result = await reader.retrieve_context(_request())

    assert result.decision == "applied"
    assert {item.kind for item in result.items} == {"view", "markdown"}
    assert any(item.kind == "view" and item.engram_id == viewed.engram_id for item in result.items)
    assert any(item.kind == "markdown" and item.engram_id == fallback.engram_id for item in result.items)


@pytest.mark.asyncio
@pytest.mark.parametrize("repeat_fallback", [False, True], ids=["one-fallback", "sensitivity-second-fallback"])
async def test_retrieve_context_executes_at_most_one_fallback(
    tmp_path: Path, retrieve_config: BrainConfig, monkeypatch: pytest.MonkeyPatch, repeat_fallback: bool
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
    store = SqliteBrainStore(str(tmp_path / "fallback.sqlite3"), vector_dim=8)
    request = RetrieveContextRequest(
        query_text="unmatched fallback query", scope=SearchScope(mode="tenant"), budget=RetrieveContextBudget()
    )
    async with _server(store, retrieve_config) as host:
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            result = await reader.retrieve_context(request)
    assert result.items == () and result.facts == ()
    assert result.decision == "applied"
    assert result.explanation.model_dump(mode="json") == {
        "outcome": "no_evidence",
        "source": "graph_then_vector",
        "fallback": "vector_once",
        "matched_ref_count": 0,
    }
    if repeat_fallback:
        with pytest.raises(AssertionError, match="one semantic fallback is the hard maximum"):
            assert searches == ["keyword", "semantic"], "one semantic fallback is the hard maximum"
    else:
        assert searches == ["keyword", "semantic"], "one semantic fallback is the hard maximum"


@pytest.mark.asyncio
async def test_retrieve_context_rejects_missing_read_token_and_malformed_payload(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: signed ``brain:read`` is required and malformed inputs fail closed.

    Sensitivity: removing RetrieveContext's permission-map entry makes the
    missing-token assertion fail; accepting unknown request fields makes the
    malformed assertion fail.
    """
    store = SqliteBrainStore(str(tmp_path / "auth.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        channel = grpc.aio.insecure_channel(host)
        try:
            stub = brain_pb2_grpc.BrainServiceStub(channel)
            with pytest.raises(grpc.aio.AioRpcError) as missing:
                await stub.RetrieveContext(contextunit_pb2.ContextUnit())
            assert missing.value.code() is grpc.StatusCode.UNAUTHENTICATED

            malformed = ContextUnit(
                payload={
                    "query_text": "x",
                    "scope": {"mode": "tenant"},
                    "budget": {"max_context_bytes": 1024},
                    "extra": True,
                }
            ).to_protobuf(contextunit_pb2)
            bearer = serialize_token(_token(Permissions.BRAIN_READ), backend=HmacBackend("platform", PLATFORM_SECRET))
            with pytest.raises(grpc.aio.AioRpcError) as invalid:
                await stub.RetrieveContext(malformed, metadata=(("authorization", f"Bearer {bearer}"),))
            assert invalid.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        finally:
            await channel.close()


@pytest.mark.asyncio
async def test_retrieve_context_distinguishes_gate_off_from_applied_empty(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: policy termination is not ordinary no-evidence.

    Sensitivity: treating an empty applied search as gate-off, or continuing a
    disabled search, changes either the decision or the closed explanation.
    """
    retrieve_config.search_cells = retrieve_config.search_cells.model_copy(update={"enabled": False})
    store = SqliteBrainStore(str(tmp_path / "gate-off.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            terminal = await reader.retrieve_context(_request())
    assert terminal.decision == "gate_off"
    assert terminal.items == () and terminal.facts == ()
    assert terminal.explanation.outcome == "degraded"

    retrieve_config.search_cells = retrieve_config.search_cells.model_copy(update={"enabled": True})
    store = SqliteBrainStore(str(tmp_path / "empty.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            empty = await reader.retrieve_context(_request())
    assert empty.decision == "applied"
    assert empty.items == () and empty.facts == ()
    assert empty.explanation.outcome == "no_evidence"


@pytest.mark.asyncio
async def test_retrieve_context_fails_closed_for_foreign_subject_scope_and_stale_parent(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: a caller never receives a foreign, out-of-scope, or stale parent.

    Sensitivity: omitting subject, exact-scope, or source-currentness checks
    causes the corresponding nonempty-result assertion to fail.
    """
    store = SqliteBrainStore(str(tmp_path / "isolation.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        source = await source_cell(store, scope_path="tenant.docs")
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as writer:
            parent = await writer.curate_engram(
                EngramCommand(
                    operation_id=uuid4(),
                    markdown="# private parent",
                    kind=EngramKind.RUNBOOK,
                    linked_cell_ids=(source.cell_id,),
                    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=source.cell_id),),
                    submitted_confidence=0.8,
                )
            )
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ, user_id="other-user"),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as foreign:
            foreign_result = await foreign.retrieve_context(_request())
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            outside = await reader.retrieve_context(_request(scope=SearchScope(mode="exact", path="outside.docs")))
        foreign_source = await source_cell(store, tenant_id="tenant-b", user_id="user-b", scope_path="tenant.docs")
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, tenant_id="tenant-b", user_id="user-b"),
            tenant_id="tenant-b",
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as foreign_writer:
            foreign_parent = await foreign_writer.curate_engram(
                EngramCommand(
                    operation_id=uuid4(),
                    markdown="# tenant-b parent",
                    kind=EngramKind.RUNBOOK,
                    linked_cell_ids=(foreign_source.cell_id,),
                    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=foreign_source.cell_id),),
                    submitted_confidence=0.8,
                )
            )
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            cross_tenant = await reader.retrieve_context(_request())
        await advance_source_cell(store, source)
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            stale = await reader.retrieve_context(_request())

    assert all(item.engram_id != parent.engram_id for item in foreign_result.items)
    assert all(item.engram_id != parent.engram_id for item in outside.items)
    assert all(item.engram_id != foreign_parent.engram_id for item in cross_tenant.items)
    assert all(item.engram_id != parent.engram_id for item in stale.items)


@pytest.mark.asyncio
async def test_retrieve_context_permission_map_sensitivity_denies_read_token_before_handler(
    tmp_path: Path, retrieve_config: BrainConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guarantee: interceptor permission-map protects RetrieveContext before dispatch.

    Sensitivity is a test-local incompatible permission mapping.  The normal
    ``brain:read`` token must become denied; pytest restores global map state.
    """
    monkeypatch.setitem(RPC_PERMISSION_MAP, "RetrieveContext", Permissions.BRAIN_WRITE)
    store = SqliteBrainStore(str(tmp_path / "permission-map.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            with pytest.raises(Exception, match="PERMISSION_DENIED"):
                await reader.retrieve_context(_request())


@pytest.mark.asyncio
async def test_retrieve_context_packs_utf8_canonical_exact_and_over_cap(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: UTF-8 canonical bytes, including Unicode and escapes, are a hard cap.

    Sensitivity: counting characters or escaped ASCII rather than canonical
    UTF-8 changes the exact/over-cap item result.
    """
    store = SqliteBrainStore(str(tmp_path / "bytes.sqlite3"), vector_dim=8)
    markdown = '# café \\\\ quoted "value"\n' * 120
    async with _server(store, retrieve_config) as host:
        parent = await _seed_parent(store, host, markdown=markdown)
        revision_query = """
            SELECT markdown, content_hash, source_hash FROM engram_revisions
            WHERE tenant_id = ? AND engram_id = ? AND revision = ?
        """
        revision_key = (TENANT_ID, str(parent.engram_id), parent.revision)
        with store.get_sqlite_connection() as db:
            before = db.execute(revision_query, revision_key).fetchone()
        assert before is not None
        assert tuple(before) == (markdown, parent.content_hash, parent.source_hash)

        def assert_revision_unchanged() -> None:
            with store.get_sqlite_connection() as db:
                after = db.execute(revision_query, revision_key).fetchone()
            assert after is not None
            assert tuple(after) == tuple(before)
            assert after["markdown"] == markdown
            assert (after["content_hash"], after["source_hash"]) == (parent.content_hash, parent.source_hash)

        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            full = await reader.retrieve_context(_request())
            assert_revision_unchanged()
            payload = {
                "items": [item.model_dump(mode="json") for item in full.items],
                "facts": [fact.model_dump(mode="json") for fact in full.facts],
            }
            exact = len(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())
            assert exact >= 1024
            exact_result = await reader.retrieve_context(_request(byte_cap=exact))
            assert_revision_unchanged()
            over_result = await reader.retrieve_context(_request(byte_cap=exact - 1))
            assert_revision_unchanged()

    assert exact_result.items == full.items
    assert over_result.items == ()
    assert over_result.explanation.outcome == "degraded"


@pytest.mark.asyncio
async def test_retrieve_context_uses_markdown_for_an_unservable_persisted_view(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: a corrupt or unservable derived View cannot suppress its valid parent.

    Sensitivity: accepting a `fidelity_failed` View changes the observed kind
    from Markdown to View; removing fallback leaves the parent absent.
    """
    store = SqliteBrainStore(str(tmp_path / "unservable.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        parent = await _seed_parent(store, host, markdown="# stable parent\n" * 80)
        view = build_engram_view(
            parent,
            EngramViewPolicySettings(
                enabled=True,
                structured_codec_enabled=False,
                max_index_bytes=65_536,
                max_sections=16,
                minimum_savings_percent=0,
                max_fidelity_delta=100,
            ),
        )
        assert view is not None
        unservable = view.model_copy(update={"status": "fidelity_failed", "pin_state": "pin_degraded"})
        unservable = unservable.model_copy(update={"content_hash": unservable.canonical_digest()})
        await store.put_engram_view(tenant_id=TENANT_ID, parent=parent, view=unservable)
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            result = await reader.retrieve_context(_request())

    item = next(item for item in result.items if item.engram_id == parent.engram_id)
    assert item.kind == "markdown"
    assert item.text == parent.markdown.strip()


@pytest.mark.asyncio
async def test_retrieve_context_projects_facts_from_metadata_not_raw_cell_content(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: fact results contain only the explicit metadata projection.

    Sensitivity: promoting cell content instead of `fact_key`/`fact_value`
    exposes the sentinel and fails the serialized public-result assertion.
    """
    store = SqliteBrainStore(str(tmp_path / "facts.sqlite3"), vector_dim=8)
    sentinel = "RAW-CELL-CONTENT-MUST-NOT-LEAK"
    async with _server(store, retrieve_config) as host:
        await store.upsert_cell(
            tenant_id=TENANT_ID,
            cell_kind="fact",
            content=f"operator-approved source material {sentinel}",
            metadata={"fact_key": "status", "fact_value": "café\\value"},
        )
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            result = await reader.retrieve_context(_request())

    assert [(fact.key, fact.value) for fact in result.facts] == [("status", "café\\value")]
    assert sentinel not in result.model_dump_json()


@pytest.mark.asyncio
async def test_retrieve_context_falls_back_when_persisted_view_digest_is_corrupt(
    tmp_path: Path, retrieve_config: BrainConfig
) -> None:
    """Guarantee: corrupted persisted derived data is not served as context.

    Sensitivity: ignoring the View digest serves `kind=view` instead of the
    independently authorized parent Markdown.
    """
    store = SqliteBrainStore(str(tmp_path / "corrupt.sqlite3"), vector_dim=8)
    async with _server(store, retrieve_config) as host:
        parent = await _seed_parent(store, host, markdown="# corrupt fallback\n" * 80)
        view = build_engram_view(
            parent,
            EngramViewPolicySettings(
                enabled=True,
                structured_codec_enabled=False,
                max_index_bytes=65_536,
                max_sections=16,
                minimum_savings_percent=0,
                max_fidelity_delta=100,
            ),
        )
        assert view is not None
        await store.put_engram_view(tenant_id=TENANT_ID, parent=parent, view=view)
        with store.get_sqlite_connection() as db:
            db.execute(
                "UPDATE engram_view_indexes SET content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
                ("f" * 64, TENANT_ID, str(parent.engram_id)),
            )
        async with BrainClient(
            host=host,
            token=_token(Permissions.BRAIN_READ),
            tenant_id=TENANT_ID,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as reader:
            result = await reader.retrieve_context(_request())

    item = next(item for item in result.items if item.engram_id == parent.engram_id)
    assert item.kind == "markdown"

"""In-process public seam oracle for CU-383 graph-first retrieval.

The test intentionally uses the production compiled Router graph, signed token,
real localhost Brain server, and normal prompt projection. No servicer, client,
or storage behavior is mocked.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from operator import methodcaller
from pathlib import Path
from typing import Protocol, TypeGuard, cast, runtime_checkable
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)
from contextunity.router.cortex.types import GraphState

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {
            "project_id": "test-project",
            "project_config": {"allowed_tenants": ["tenant-a"], "graph": {}},
        },
        "tenant_id": "tenant-a",
        "session_id": "graph-first-empty",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "__token__": token,
    }


@pytest.mark.asyncio
async def test_compiled_router_uses_the_public_graph_first_reader_for_terminal_no_evidence(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C1/C2: C0+C1 selects the canonical graph-first public Brain boundary.

    A pass-through server interceptor observes the production gRPC boundary
    while the actual Brain servicer, permission interceptor, SQLite store,
    Router compiler, and Router-created client remain in use. No client,
    servicer, or storage behavior is replaced.

    Mutations detected: routing C0-on through legacy ``QueryCells``, bypassing
    the graph-first resolver after a matching seed, emitting UDB for either
    normal outcome, injecting raw Cell text, or injecting material for an
    unmatched read break this test.
    """
    from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import SearchScope, brain_pb2_grpc
    from contextunity.core.cell_source import (
        CellSourceCommand,
        CellSourceRecord,
        CellSourceRef,
        CellSourceSubject,
        NormalizationProfile,
    )
    from contextunity.core.engrams import (
        EngramCommand,
        EngramEvidenceUuidRef,
        EngramKind,
    )
    from contextunity.core.sdk import BrainClient
    from contextunity.router.core.config import get_core_config, reset_core_config
    from contextunity.router.core.config.main import RouterConfig
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from contextunity.router.cortex.compiler.memory_injection.prompt import (
        format_memory_context_for_prompt,
    )
    from contextunity.router.cortex.fault_spool import (
        get_router_fault_spool,
        reset_router_fault_spool,
    )
    from langchain_core.messages import HumanMessage

    calls: list[str] = []

    class RecordingBoundaryInterceptor(grpc.aio.ServerInterceptor):
        async def intercept_service[_TRequest, _TResponse](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails],
                Awaitable[grpc.RpcMethodHandler[_TRequest, _TResponse] | None],
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_TRequest, _TResponse] | None:
            calls.append(handler_call_details.method)
            return await continuation(handler_call_details)

    config = RouterConfig.model_validate(
        {
            "memory": {"graph_first_retrieval": {"enabled": True}},
        }
    )
    assert config.memory.graph_first_retrieval.enabled is True
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    reset_core_config()
    config = brain_permission_config
    config.embeddings.provider = "deterministic"
    config.embeddings.dimension = 8
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    storage = SqliteBrainStore(db_path=str(tmp_path / "graph-first-empty.sqlite3"), vector_dim=8)
    server = grpc.aio.server(
        interceptors=[
            RecordingBoundaryInterceptor(),
            BrainPermissionInterceptor(shield_url="", config=config),
        ]
    )
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    router_config = get_core_config()
    monkeypatch.setattr(router_config, "brain_url", f"127.0.0.1:{port}")
    # Enable the real Router UDB outbox and observe its read-only status after
    # the normal empty read. This is the actual production output boundary,
    # not a patched reporter or mocked UDB client.
    router_config.memory.udb.enabled = True
    router_config.memory.udb.fault_spool_enabled = True
    router_config.memory.udb.fault_spool = router_config.memory.udb.fault_spool.model_copy(
        update={"root": tmp_path / "graph-first-fault-spool"}
    )
    reset_router_fault_spool()
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "brain:read",
            "brain:write",
            "admin:write",
            "memory:read",
            "memory:write",
            "router:execute",
        ),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600.0,
    )
    nodes: list[CompilerNodeSpec] = [
        {
            "name": "format",
            "type": "tool",
            "tool_binding": "router_format_output",
            "pii_masking": False,
            "config": {"tool_config": {"default_format": "json"}},
        }
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "format"},
        {"from_node": "format", "to_node": "__end__"},
    ]
    manifest: ProjectManifest = {
        "config": {"memory": {"inject": True}},
        "services": {"brain": {"enabled": True}},
    }
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
    assert _is_compiled_graph(compiled)
    try:
        async with BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="tenant-a") as seed:
            document = await seed.ingest_document(
                command=CellSourceCommand(
                    operation_id=uuid4(),
                    subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
                    expected_revision_id=None,
                    reactivate_deleted=False,
                    source=CellSourceRef(
                        kind="documentation",
                        source_uri="file://docs/graph-first.md",
                        source_key="docs/graph-first.md",
                    ),
                    scope_path=None,
                    visibility="tenant",
                    normalization_profile=NormalizationProfile(
                        profile_id="documentation-symbols", profile_version="1.0.0"
                    ),
                    records=(
                        CellSourceRecord(
                            record_key="graph-first:1",
                            search_text="graph-first resolver marker",
                            title="docs/graph-first.md",
                            payload={
                                "source_path": "docs/graph-first.md",
                                "symbol": "graph-first:1",
                                "doc_type": "markdown",
                            },
                        ),
                    ),
                )
            )
            assert document.outcome == "created"
            seeded_cells = (
                await seed.search_cells(
                    tenant_id="tenant-a",
                    query_text="graph-first resolver marker",
                    scope=SearchScope(mode="tenant"),
                    # Preserve the authoritative tenant and scope. The unique
                    # query is intentionally source/kind-neutral: the producer
                    # owns those classifications, and graph-first must consume
                    # its authorized canonical result rather than infer them.
                    limit=1,
                )
            ).require_applied()
            assert len(seeded_cells) == 1
            cell_id = UUID(seeded_cells[0].id)
            curated = await seed.curate_engram(
                EngramCommand(
                    operation_id=uuid4(),
                    markdown="# Graph-first resolver evidence\n" * 80,
                    kind=EngramKind.RUNBOOK,
                    linked_cell_ids=(cell_id,),
                    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
                    submitted_confidence=0.8,
                )
            )
            assert curated.eligibility.eligible is True
        view = build_engram_view(
            curated,
            EngramViewPolicySettings(
                enabled=True,
                max_index_bytes=65_536,
                max_sections=16,
                max_fidelity_delta=100,
            ),
        )
        assert view is not None
        await storage.put_engram_view(tenant_id="tenant-a", parent=curated, view=view)

        # Seed calls are intentionally outside the Router assertion. From this
        # point each recorded RPC comes from one actual compiled Router run.
        calls.clear()
        token_ref = set_current_access_token(token)
        try:
            matched_state = _state(token)
            matched_state["messages"] = [HumanMessage(content="graph-first resolver marker")]
            matched_update = await compiled.ainvoke(matched_state)
            matched_status = get_router_fault_spool().status()
        finally:
            reset_current_access_token(token_ref)

        assert is_object_dict(matched_update)
        matched_observable_state = cast(GraphState, {**matched_state, **matched_update})
        matched_prompt = format_memory_context_for_prompt(matched_observable_state)
        assert matched_prompt is not None
        assert all(line.text.strip() in matched_prompt for line in view.lines)
        assert curated.markdown not in matched_prompt
        assert "graph-first resolver marker" not in matched_prompt
        assert sum(method.endswith("/RetrieveContext") for method in calls) == 1
        assert not any(
            method.endswith(f"/{primitive}")
            for method in calls
            for primitive in ("SearchCells", "QueryEngrams", "TraverseCellGraph", "ResolveEngramsByEvidenceRefs")
        )
        assert not any(
            method.endswith(f"/{udb_rpc}")
            for method in calls
            for udb_rpc in (
                "ReportFaultOccurrence",
                "ReportMitigationAttempt",
                "ReportRecoveryEvidence",
            )
        )
        assert matched_status.pending_count == 0
        assert matched_status.replayed_count == 0
        assert matched_status.poison_count == 0

        # Test-local durable fault injection: the same current authorized
        # parent must reach Router as Markdown when its derived View is corrupt.
        with storage.get_sqlite_connection() as db:
            db.execute(
                "UPDATE engram_view_indexes SET content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
                ("f" * 64, "tenant-a", str(curated.engram_id)),
            )
        calls.clear()
        token_ref = set_current_access_token(token)
        try:
            fallback_state = _state(token)
            fallback_state["messages"] = [HumanMessage(content="graph-first resolver marker")]
            fallback_update = await compiled.ainvoke(fallback_state)
        finally:
            reset_current_access_token(token_ref)
        assert is_object_dict(fallback_update)
        fallback_prompt = (
            format_memory_context_for_prompt(cast(GraphState, {**fallback_state, **fallback_update})) or ""
        )
        assert curated.markdown.strip() in fallback_prompt
        assert sum(method.endswith("/RetrieveContext") for method in calls) == 1

        calls.clear()
        token_ref = set_current_access_token(token)
        try:
            unmatched_state = _state(token)
            unmatched_state["messages"] = [HumanMessage(content="unmatched graph-first query")]
            unmatched_update = await compiled.ainvoke(unmatched_state)
            unmatched_status = get_router_fault_spool().status()
        finally:
            reset_current_access_token(token_ref)
    finally:
        await server.stop(5.0)
        reset_core_config()
        reset_router_fault_spool()

    assert is_object_dict(unmatched_update)
    unmatched_observable_state = cast(GraphState, {**unmatched_state, **unmatched_update})
    unmatched_prompt = format_memory_context_for_prompt(unmatched_observable_state) or ""
    # `_memory_save` may contribute existing, permitted legacy conversation
    # context. A graph-first no-evidence decision must add neither the seeded
    # Engram Markdown nor raw canonical Cell material to that projection.
    assert "# Graph-first resolver evidence" not in unmatched_prompt
    assert "graph-first resolver marker" not in unmatched_prompt
    assert sum(method.endswith("/RetrieveContext") for method in calls) == 1
    assert not any(
        method.endswith(f"/{primitive}")
        for method in calls
        for primitive in ("SearchCells", "QueryEngrams", "TraverseCellGraph", "ResolveEngramsByEvidenceRefs")
    )
    assert not any(
        method.endswith(f"/{udb_rpc}")
        for method in calls
        for udb_rpc in (
            "ReportFaultOccurrence",
            "ReportMitigationAttempt",
            "ReportRecoveryEvidence",
        )
    )
    assert unmatched_status.pending_count == 0
    assert unmatched_status.replayed_count == 0
    assert unmatched_status.poison_count == 0


@pytest.mark.asyncio
async def test_compiled_router_falls_back_once_to_distinct_materialized_semantic_engram(
    tmp_path: Path,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C6 contract-seam: materialized vectors cause one distinct fallback.

    Mutations detected: absent materialization, omitted semantic fallback, or
    semantic returning the keyword Cell. Queue setup is not CU-464 evidence.
    """
    from contextunity.brain.core.config import (
        EmbeddingEnrichmentConfig,
        EmbeddingProviderConfig,
        PostgresConfig,
    )
    from contextunity.brain.core.config import (
        reset_core_config as reset_brain_core_config,
    )
    from contextunity.brain.core.config import (
        set_core_config as set_brain_core_config,
    )
    from contextunity.brain.core.config.main import BrainConfig, CellEdgesConfig, EngramsConfig
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import SearchScope, brain_pb2_grpc
    from contextunity.core import contextunit_pb2 as core_pb
    from contextunity.core.cell_source import (
        CellSourceCommand,
        CellSourceRecord,
        CellSourceRef,
        CellSourceSubject,
        NormalizationProfile,
    )
    from contextunity.core.config import SharedSecurityConfig
    from contextunity.core.config import get_core_config as get_shared_core_config
    from contextunity.core.config.models import RedisConfig
    from contextunity.core.engrams import (
        EngramCommand,
        EngramEvidenceUuidRef,
        EngramKind,
    )
    from contextunity.core.sdk import BrainClient
    from contextunity.core.sdk.payload import get_bool, get_required_str, get_str
    from contextunity.router.core.config import (
        RouterConfig,
    )
    from contextunity.router.core.config import (
        reset_core_config as reset_router_core_config,
    )
    from contextunity.router.core.config import (
        set_core_config as set_router_core_config,
    )
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from contextunity.router.cortex.compiler.memory_injection.prompt import (
        format_memory_context_for_prompt,
    )
    from langchain_core.messages import HumanMessage

    query_text = "w0b keyword anchor"
    keyword_text = f"{query_text} textual-marker"
    semantic_text = "semantic-candidate-25632"
    semantic_markdown = "# W0B semantic Engram"
    methods: list[str] = []

    class RecordingBoundaryInterceptor(grpc.aio.ServerInterceptor):
        async def intercept_service[_TRequest, _TResponse](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails],
                Awaitable[grpc.RpcMethodHandler[_TRequest, _TResponse] | None],
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_TRequest, _TResponse] | None:
            methods.append(handler_call_details.method)
            return await continuation(handler_call_details)

    class RecordingBrainService(BrainService):
        """Delegate the real composite response after observing its sole RPC."""

        async def RetrieveContext(
            self,
            request: core_pb.ContextUnit,
            context: grpc.ServicerContext,
        ) -> core_pb.ContextUnit:
            return await super().RetrieveContext(request, context)

    brain_config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret="test-secret-1234"),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic",
            dimension=8,
            space_id="w0b-materialized-v1",
        ),
        embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True),
        cell_edges=CellEdgesConfig(enabled=True),
        engrams=EngramsConfig(enabled=True),
    )
    set_brain_core_config(brain_config)
    storage = SqliteBrainStore(db_path=str(tmp_path / "w0b-materialized.sqlite3"), vector_dim=8)
    server = grpc.aio.server(
        interceptors=[RecordingBoundaryInterceptor(), BrainPermissionInterceptor(shield_url="", config=brain_config)]
    )
    brain_pb2_grpc.add_BrainServiceServicer_to_server(RecordingBrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    host = f"127.0.0.1:{port}"
    scope = SearchScope(mode="tenant")

    def mint(*permissions: str) -> ContextToken:
        return token_builder.mint_root(
            user_ctx={},
            permissions=permissions,
            project_binding=ProjectBound("test-project"),
            allowed_tenants=("tenant-a",),
            user_id="user-a",
            ttl_s=3600.0,
        )

    writer_token = mint("brain:write")
    curator_token = mint("brain:write", "admin:write")
    materializer_token = mint("brain:embed")
    reader_token = mint("brain:read")
    router_token = mint("brain:read", "memory:read", "memory:write", "router:execute")

    try:
        await server.start()
        async with BrainClient(host=host, token=writer_token, tenant_id="tenant-a") as writer:
            for source_path, record_key, search_text in (
                ("docs/w0b-keyword.md", "w0b-keyword", keyword_text),
                ("docs/w0b-semantic.md", "w0b-semantic", semantic_text),
            ):
                result = await writer.ingest_document(
                    command=CellSourceCommand(
                        operation_id=uuid4(),
                        subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
                        expected_revision_id=None,
                        reactivate_deleted=False,
                        source=CellSourceRef(
                            kind="documentation",
                            source_uri=f"file://{source_path}",
                            source_key=source_path,
                        ),
                        scope_path=None,
                        visibility="tenant",
                        normalization_profile=NormalizationProfile(
                            profile_id="documentation-symbols", profile_version="1.0.0"
                        ),
                        records=(
                            CellSourceRecord(
                                record_key=record_key,
                                search_text=search_text,
                                title=source_path,
                                payload={
                                    "source_path": source_path,
                                    "symbol": record_key,
                                    "doc_type": "markdown",
                                },
                            ),
                        ),
                    )
                )
                assert result.outcome == "created"

        async with BrainClient(host=host, token=reader_token, tenant_id="tenant-a") as reader:
            keyword_seed = await reader.search_cells(
                tenant_id="tenant-a",
                query_text=keyword_text,
                scope=scope,
                limit=1,
                retrieval_strategy="keyword",
            )
            semantic_seed = await reader.search_cells(
                tenant_id="tenant-a",
                query_text=semantic_text,
                scope=scope,
                limit=1,
                retrieval_strategy="keyword",
            )
            keyword_seed_cells = keyword_seed.require_applied()
            semantic_seed_cells = semantic_seed.require_applied()
            assert len(keyword_seed_cells) == 1
            assert len(semantic_seed_cells) == 1
            keyword_seed_id = keyword_seed_cells[0].id
            semantic_seed_id = semantic_seed_cells[0].id
            assert keyword_seed_id != semantic_seed_id
            keyword_seed_hash = keyword_seed_cells[0].content_hash
            semantic_seed_hash = semantic_seed_cells[0].content_hash
            assert keyword_seed_hash is not None
            assert semantic_seed_hash is not None
            capability = await reader.get_embedding_capability(tenant_id="tenant-a")

        assert capability["status"] == "ready"
        assert capability["vector_backend_available"] is True

        async with BrainClient(host=host, token=writer_token, tenant_id="tenant-a") as writer:
            for cell_id, content_hash in (
                (keyword_seed_id, keyword_seed_hash),
                (semantic_seed_id, semantic_seed_hash),
            ):
                receipt = await writer.enqueue_cell_embedding(
                    tenant_id="tenant-a",
                    cell_id=cell_id,
                    content_hash=content_hash,
                )
                assert get_str(receipt, "status") == "pending"

        async with BrainClient(host=host, token=materializer_token, tenant_id="tenant-a") as materializer:
            jobs = await materializer.claim_cell_embedding_jobs(tenant_id="tenant-a", limit=2)
            assert len(jobs) == 2
            for job in jobs:
                completed = await materializer.embed_claimed_cell(
                    tenant_id="tenant-a",
                    job_id=get_required_str(job, "job_id"),
                    lease_id=get_required_str(job, "lease_id"),
                )
                assert get_str(completed, "status") == "ready"

        async with BrainClient(host=host, token=reader_token, tenant_id="tenant-a") as reader:
            for cell_id, content_hash in (
                (keyword_seed_id, keyword_seed_hash),
                (semantic_seed_id, semantic_seed_hash),
            ):
                status = await reader.get_cell_embedding_status(
                    tenant_id="tenant-a",
                    cell_id=cell_id,
                    content_hash=content_hash,
                )
                assert get_str(status, "status") == "ready"
                assert get_bool(status, "vector_present") is True

            keyword_result = await reader.search_cells(
                tenant_id="tenant-a",
                query_text=query_text,
                scope=scope,
                limit=1,
                retrieval_strategy="keyword",
            )
            semantic_result = await reader.search_cells(
                tenant_id="tenant-a",
                query_text=query_text,
                scope=scope,
                limit=1,
                retrieval_strategy="semantic",
            )
            keyword_cells = keyword_result.require_applied()
            semantic_cells = semantic_result.require_applied()
            assert [cell.id for cell in keyword_cells] == [keyword_seed_id]
            assert [cell.id for cell in semantic_cells] == [semantic_seed_id]
            assert keyword_cells[0].vector_score is None
            assert semantic_cells[0].vector_score is not None

        async with BrainClient(host=host, token=curator_token, tenant_id="tenant-a") as curator:
            curated = await curator.curate_engram(
                EngramCommand(
                    operation_id=uuid4(),
                    markdown=semantic_markdown,
                    kind=EngramKind.RUNBOOK,
                    linked_cell_ids=(UUID(semantic_seed_id),),
                    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(semantic_seed_id)),),
                    submitted_confidence=0.8,
                )
            )
            assert curated.eligibility.eligible is True

        router_config = RouterConfig.model_validate(
            {
                "local_mode": True,
                "redis": {"enabled": False},
                "shield_url": "",
                "brain_url": host,
                "memory": {"graph_first_retrieval": {"enabled": True}},
            }
        )
        set_router_core_config(router_config)
        monkeypatch.setattr(get_shared_core_config(), "brain_url", host)
        nodes: list[CompilerNodeSpec] = [
            {
                "name": "format",
                "type": "tool",
                "tool_binding": "router_format_output",
                "pii_masking": False,
                "config": {"tool_config": {"default_format": "json"}},
            }
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "format"},
            {"from_node": "format", "to_node": "__end__"},
        ]
        manifest: ProjectManifest = {
            "config": {"memory": {"inject": True}},
            "services": {"brain": {"enabled": True}},
        }
        compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
        assert _is_compiled_graph(compiled)

        methods.clear()
        token_ref = set_current_access_token(router_token)
        try:
            state = _state(router_token)
            state["messages"] = [HumanMessage(content=query_text)]
            update = await compiled.ainvoke(state)
        finally:
            reset_current_access_token(token_ref)
    finally:
        await server.stop(5.0)
        reset_router_core_config()
        reset_brain_core_config()

    assert is_object_dict(update)
    observable_state = cast(GraphState, {**state, **update})
    memory = observable_state.get("memory")
    assert is_object_dict(memory)
    assert memory.get("engram_markdown") == [semantic_markdown]
    prompt = format_memory_context_for_prompt(observable_state)
    assert prompt is not None
    assert semantic_markdown in prompt
    retrieval_family = tuple(
        method
        for method in methods
        if method.rsplit("/", 1)[-1]
        in {
            "RetrieveContext",
            "SearchCells",
            "QueryEngrams",
            "TraverseCellGraph",
            "ResolveEngramsByEvidenceRefs",
            "QueryCells",
        }
    )
    assert retrieval_family == ("/contextunity.brain.BrainService/RetrieveContext",)

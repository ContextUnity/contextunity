"""Independent in-process proof for CU-383 graph-first resolver boundaries."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from math import ceil
from operator import methodcaller
from pathlib import Path
from time import perf_counter
from typing import Protocol, TypeGuard, cast, runtime_checkable
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.types import GraphState

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _state(token: ContextToken, *, tenant_id: str, trace_id: str) -> GraphState:
    return {
        "messages": [],
        "metadata": {
            "project_id": "test-project",
            "project_config": {"allowed_tenants": [tenant_id], "graph": {}},
        },
        "tenant_id": tenant_id,
        "session_id": f"w4a-{tenant_id}-{trace_id}",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": trace_id,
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
async def test_compiled_graph_first_resolver_is_batched_authorized_and_run_isolated(
    tmp_path: Path,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C3/W4.A: public resolution is bounded, authorized, and run-isolated.

    The malformed-ref and exact-scope calls are controlled sensitivity inputs.
    The server observer delegates all actual responses to ``BrainService``;
    it only preserves composite request payloads and RPC method names.
    """
    from contextunity.brain.core.config import (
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
    from contextunity.core import ContextUnit, SearchScope, brain_pb2_grpc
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
    from contextunity.core.engram_resolution import (
        BrainCellResolutionRef,
        ResolveEngramsByEvidenceRefsRequest,
    )
    from contextunity.core.engrams import (
        EngramCommand,
        EngramEvidenceUuidRef,
        EngramKind,
    )
    from contextunity.core.sdk import BrainClient
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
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

    methods: list[str] = []
    retrieve_context_payloads: list[dict[str, object]] = []

    class RecordingBoundary(grpc.aio.ServerInterceptor):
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

    class RetrieveContextRecordingBrainService(BrainService):
        async def RetrieveContext(
            self, request: core_pb.ContextUnit, context: grpc.ServicerContext
        ) -> core_pb.ContextUnit:
            payload = ContextUnit.from_protobuf(request).payload
            assert is_object_dict(payload)
            retrieve_context_payloads.append(dict(payload))
            return await super().RetrieveContext(request, context)

    brain_config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret="test-secret-1234"),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="w4a-resolver-v1"),
        cell_edges=CellEdgesConfig(enabled=True),
        engrams=EngramsConfig(enabled=True),
    )
    set_brain_core_config(brain_config)
    storage = SqliteBrainStore(db_path=str(tmp_path / "w4a-resolver.sqlite3"), vector_dim=8)
    server = grpc.aio.server(
        interceptors=[RecordingBoundary(), BrainPermissionInterceptor(shield_url="", config=brain_config)]
    )
    brain_pb2_grpc.add_BrainServiceServicer_to_server(RetrieveContextRecordingBrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    host = f"127.0.0.1:{port}"

    def mint(tenant_id: str, user_id: str, *permissions: str) -> ContextToken:
        return token_builder.mint_root(
            user_ctx={},
            permissions=permissions,
            project_binding=ProjectBound("test-project"),
            allowed_tenants=(tenant_id,),
            user_id=user_id,
            ttl_s=3600.0,
        )

    a_writer = mint("tenant-a", "user-a", "brain:write")
    a_curator = mint("tenant-a", "user-a", "brain:write", "admin:write")
    a_reader = mint("tenant-a", "user-a", "brain:read")
    a_router = mint("tenant-a", "user-a", "brain:read", "memory:read", "memory:write", "router:execute")
    b_writer = mint("tenant-b", "user-b", "brain:write")
    b_curator = mint("tenant-b", "user-b", "brain:write", "admin:write")
    b_router = mint("tenant-b", "user-b", "brain:read", "memory:read", "memory:write", "router:execute")
    direct_channel: grpc.aio.Channel | None = None

    async def seed(
        *,
        tenant_id: str,
        user_id: str,
        writer: ContextToken,
        curator: ContextToken,
        values: tuple[str, ...],
    ) -> tuple[str, ...]:
        async with BrainClient(host=host, token=writer, tenant_id=tenant_id) as client:
            for index in range(len(values)):
                doc_path = f"docs/w4a-{tenant_id}-{index}.md"
                result = await client.ingest_document(
                    command=CellSourceCommand(
                        operation_id=uuid4(),
                        subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
                        expected_revision_id=None,
                        reactivate_deleted=False,
                        source=CellSourceRef(
                            kind="documentation",
                            source_uri=f"file://{doc_path}",
                            source_key=doc_path,
                        ),
                        scope_path="docs.allowed",
                        visibility="tenant",
                        normalization_profile=NormalizationProfile(
                            profile_id="documentation-symbols", profile_version="1.0.0"
                        ),
                        records=(
                            CellSourceRecord(
                                record_key=f"w4a-{tenant_id}-{index}",
                                search_text="w4a resolver anchor",
                                title=doc_path,
                                payload={
                                    "source_path": doc_path,
                                    "symbol": f"w4a-{tenant_id}-{index}",
                                    "doc_type": "markdown",
                                },
                            ),
                        ),
                    )
                )
                assert result.outcome == "created"
            cells = (
                await client.search_cells(
                    tenant_id=tenant_id,
                    query_text="w4a resolver anchor",
                    scope=SearchScope(mode="tenant"),
                    limit=len(values),
                    retrieval_strategy="keyword",
                )
            ).require_applied()
        assert len(cells) == len(values)
        cell_ids = tuple(cell.id for cell in cells)
        async with BrainClient(host=host, token=curator, tenant_id=tenant_id) as client:
            for cell_id, markdown in zip(cell_ids, values, strict=True):
                curated = await client.curate_engram(
                    EngramCommand(
                        operation_id=uuid4(),
                        markdown=markdown,
                        kind=EngramKind.RUNBOOK,
                        linked_cell_ids=(UUID(cell_id),),
                        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(cell_id)),),
                        submitted_confidence=0.8,
                    )
                )
                assert curated.eligibility.eligible is True
        return cell_ids

    async def run(
        compiled: _CompiledGraph,
        token: ContextToken,
        *,
        tenant_id: str,
        trace_id: str,
        cache: dict[str, object] | None = None,
        measure: bool = False,
    ) -> tuple[dict[str, object], float | None]:
        state = _state(token, tenant_id=tenant_id, trace_id=trace_id)
        state["messages"] = [HumanMessage(content="w4a resolver anchor")]
        if cache is not None:
            cast(dict[str, object], state)["_memory_read_cache"] = cache
        token_ref = set_current_access_token(token)
        try:
            started = perf_counter() if measure else None
            update = await compiled.ainvoke(state)
            elapsed = perf_counter() - started if started is not None else None
        finally:
            reset_current_access_token(token_ref)
        assert is_object_dict(update)
        return {**state, **update}, elapsed

    try:
        await server.start()
        cell_ids_a = await seed(
            tenant_id="tenant-a",
            user_id="user-a",
            writer=a_writer,
            curator=a_curator,
            values=("# W4A tenant-A first", "# W4A tenant-A second"),
        )
        cell_ids_b = await seed(
            tenant_id="tenant-b",
            user_id="user-b",
            writer=b_writer,
            curator=b_curator,
            values=("# W4A tenant-B foreign",),
        )

        # S-W4A-MALFORMED-REF: this is a signed direct public gRPC call, so
        # validation is exercised at Brain rather than model construction.
        direct_channel = grpc.aio.insecure_channel(host)
        direct_stub = brain_pb2_grpc.BrainServiceStub(direct_channel)
        malformed = ContextUnit(
            payload={
                "evidence_refs": [{"kind": "brain_cell", "id": "not-a-uuid"}],
                "scope": {"mode": "tenant"},
                "limit": 1,
            }
        ).to_protobuf(core_pb)
        bearer = serialize_token(a_reader, backend=HmacBackend("test-project", "test-secret-1234"))
        with pytest.raises(grpc.aio.AioRpcError) as malformed_error:
            await direct_stub.ResolveEngramsByEvidenceRefs(malformed, metadata=(("authorization", f"Bearer {bearer}"),))
        assert malformed_error.value.code() == grpc.StatusCode.INVALID_ARGUMENT

        # S-W4A-OUTSIDE-EXACT: an authorized ref remains non-resolvable when
        # the requested exact scope does not include its source scope.
        async with BrainClient(host=host, token=a_reader, tenant_id="tenant-a") as reader:
            outside_exact = await reader.resolve_engrams_by_evidence_refs(
                ResolveEngramsByEvidenceRefsRequest(
                    evidence_refs=(BrainCellResolutionRef(id=UUID(cell_ids_a[0])),),
                    scope=SearchScope(mode="exact", path="docs.excluded"),
                    limit=2,
                )
            )
            foreign_tenant = await reader.resolve_engrams_by_evidence_refs(
                ResolveEngramsByEvidenceRefsRequest(
                    evidence_refs=(BrainCellResolutionRef(id=UUID(cell_ids_b[0])),),
                    scope=SearchScope(mode="tenant"),
                    limit=2,
                )
            )
        assert outside_exact.matches == ()
        assert foreign_tenant.matches == ()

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
        candidate: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
        assert _is_compiled_graph(candidate)
        performance_nodes: list[CompilerNodeSpec] = [
            {
                "name": "brain_memory_read",
                "type": "tool",
                "tool_binding": "brain_memory_read",
                "pii_masking": False,
                "config": {
                    "state_output_key": "memory",
                    "tool_config": {
                        "include_facts": True,
                        "include_conversation_history": False,
                    },
                },
            },
            {
                "name": "format",
                "type": "tool",
                "tool_binding": "router_format_output",
                "pii_masking": False,
                "config": {"tool_config": {"default_format": "json"}},
            },
        ]
        performance_edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "brain_memory_read"},
            {"from_node": "brain_memory_read", "to_node": "format"},
            {"from_node": "format", "to_node": "__end__"},
        ]
        performance_manifest: ProjectManifest = {
            "config": {"memory": {"inject": False}},
            "services": {"brain": {"enabled": True}},
        }
        performance_candidate: object = methodcaller("compile")(
            build_local_graph(performance_nodes, performance_edges, performance_manifest)
        )
        assert _is_compiled_graph(performance_candidate)

        methods.clear()
        retrieve_context_payloads.clear()
        normal, _ = await run(candidate, a_router, tenant_id="tenant-a", trace_id=str(uuid4()))
        normal_memory = normal.get("memory")
        assert is_object_dict(normal_memory)
        assert set(cast(list[str], normal_memory.get("engram_markdown"))) == {
            "# W4A tenant-A first",
            "# W4A tenant-A second",
        }
        normal_prompt = format_memory_context_for_prompt(cast(GraphState, normal)) or ""
        assert "# W4A tenant-A first" in normal_prompt
        assert "# W4A tenant-A second" in normal_prompt
        assert "# W4A tenant-B foreign" not in normal_prompt
        assert sum(method.endswith("/RetrieveContext") for method in methods) == 1
        assert not any(method.endswith("/QueryCells") for method in methods)
        assert len(retrieve_context_payloads) == 1
        assert retrieve_context_payloads[0].get("query_text") == "w4a resolver anchor"
        assert "conversation_history" not in retrieve_context_payloads[0]
        cache = normal_memory.get("_memory_read_cache")
        assert is_object_dict(cache) and cache

        # A cached value transplanted across trace, authority, and tenant must
        # not suppress Brain resolution; this intentionally makes no claim
        # about same-tenant cross-subject visibility policy.
        methods.clear()
        retrieve_context_payloads.clear()
        transplanted, _ = await run(
            candidate,
            b_router,
            tenant_id="tenant-b",
            trace_id=str(uuid4()),
            cache=dict(cache),
        )
        transplanted_prompt = format_memory_context_for_prompt(cast(GraphState, transplanted)) or ""
        transplanted_memory = transplanted.get("memory")
        assert is_object_dict(transplanted_memory)
        assert transplanted_memory.get("cache_hit") is False
        assert "# W4A tenant-B foreign" in transplanted_prompt
        assert "# W4A tenant-A first" not in transplanted_prompt
        assert sum(method.endswith("/RetrieveContext") for method in methods) == 1

        # Warmup is excluded. Every timed sample has a distinct run constraint,
        # which precludes reuse of the prior per-run cache key.
        await run(performance_candidate, a_router, tenant_id="tenant-a", trace_id=str(uuid4()))
        durations: list[float] = []
        for _ in range(20):
            sample, duration = await run(
                performance_candidate,
                a_router,
                tenant_id="tenant-a",
                trace_id=str(uuid4()),
                measure=True,
            )
            assert duration is not None
            durations.append(duration)
            sample_prompt = format_memory_context_for_prompt(cast(GraphState, sample)) or ""
            assert "# W4A tenant-A first" in sample_prompt
            assert "# W4A tenant-A second" in sample_prompt
        p95_seconds = sorted(durations)[ceil(0.95 * len(durations)) - 1]
        # This localhost graph and SQLite smoke bound catches stalled resolution;
        # call count above proves batching independently of host scheduling.
        assert p95_seconds <= 0.500, sorted(durations)
    finally:
        if direct_channel is not None:
            await direct_channel.close()
        await server.stop(5.0)
        reset_router_core_config()
        reset_brain_core_config()

"""Real Router memory reads reuse Brain transport across signed client facades."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound
from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import BrainMemoryReadConfig
from contextunity.router.cortex.types import GraphState

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _token(token_builder: TokenBuilder, tenant_id: str, user_id: str) -> ContextToken:
    """Mint a signed user token with the permissions needed for seed and read."""
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "admin:write", "memory:read"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        ttl_s=3600.0,
    )


def _state(token: ContextToken, *, tenant_id: str, query: str) -> GraphState:
    """Build one ordinary Router graph state for the production memory reader."""
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": tenant_id,
        "session_id": f"transport-reuse-{tenant_id}",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": str(uuid4()),
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "brain_memory_read",
        "_raw_output": "",
        "dynamic": {"query": query},
        "__token__": token,
    }


async def _seed_engram(
    *,
    host: str,
    token: ContextToken,
    tenant_id: str,
    user_id: str,
    query: str,
    markdown: str,
) -> None:
    """Write one tenant-owned Cell and Engram through the signed Brain SDK."""
    from contextunity.core.cell_source import (
        CellSourceCommand,
        CellSourceRecord,
        CellSourceRef,
        CellSourceSubject,
        NormalizationProfile,
    )
    from contextunity.core.sdk import BrainClient

    source_path = f"docs/{tenant_id}.md"
    async with BrainClient(host=host, token=token, tenant_id=tenant_id) as client:
        ingested = await client.ingest_document(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
                expected_revision_id=None,
                reactivate_deleted=False,
                source=CellSourceRef(
                    kind="documentation",
                    source_uri=f"file://{source_path}",
                    source_key=source_path,
                ),
                scope_path="docs.allowed",
                visibility="tenant",
                normalization_profile=NormalizationProfile(profile_id="documentation-symbols", profile_version="1.0.0"),
                records=(
                    CellSourceRecord(
                        record_key=f"transport-reuse:{tenant_id}",
                        search_text=query,
                        title=source_path,
                        payload={
                            "source_path": source_path,
                            "symbol": f"transport-reuse:{tenant_id}",
                            "doc_type": "markdown",
                        },
                    ),
                ),
            )
        )
        assert ingested.outcome == "created"
        cells = (
            await client.search_cells(
                tenant_id=tenant_id,
                query_text=query,
                scope=SearchScope(mode="tenant"),
                limit=1,
                retrieval_strategy="keyword",
            )
        ).require_applied()
        assert len(cells) == 1
        cell_id = UUID(cells[0].id)
        curated = await client.curate_engram(
            EngramCommand(
                operation_id=uuid4(),
                markdown=markdown,
                kind=EngramKind.RUNBOOK,
                linked_cell_ids=(cell_id,),
                evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
                submitted_confidence=0.8,
            )
        )
    assert curated.eligibility.eligible is True


@pytest.mark.asyncio
async def test_router_memory_reads_reuse_localhost_brain_transport_with_distinct_authority(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C10/G3: real Router reads reuse one Brain connection without sharing auth.

    Sensitivity: constructing a new transport per lease changes the observed
    server peer; reusing one client's authorization returns the wrong tenant's
    data or fails the second read. The focused pool tests separately prove
    facade identity, target separation, retryable creation failure, and drain.
    """
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc, contextunit_pb2
    from contextunity.router.cortex.compiler.platform_tools.brain import transport_pool
    from contextunity.router.cortex.compiler.platform_tools.brain.read_memory import (
        brain_memory_read_executor,
    )
    from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import (
        BrainTransportPool,
        get_brain_transport_pool,
        install_brain_transport_pool,
    )

    config = brain_permission_config
    config.embeddings.provider = "deterministic"
    config.embeddings.dimension = 8
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.engram_view = config.engram_view.model_copy(update={"enabled": False})
    storage = SqliteBrainStore(db_path=str(tmp_path / "transport-reuse.sqlite3"), vector_dim=8)
    completed_reads: list[tuple[str, str]] = []

    class RecordingBrainService(BrainService):
        async def RetrieveContext(
            self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
        ) -> contextunit_pb2.ContextUnit:
            response = await super().RetrieveContext(request, context)
            authorization = ""
            for key, value in context.invocation_metadata():
                if key == "authorization" and isinstance(value, str):
                    authorization = value
                    break
            completed_reads.append((context.peer(), authorization))
            return response

    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(RecordingBrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    host = f"127.0.0.1:{port}"
    pool: BrainTransportPool | None = None
    try:
        await server.start()
        tenants: tuple[tuple[str, str, str, str], ...] = (
            ("tenant-a", "user-a", "router marker tenant a", "# Runbook A"),
            ("tenant-b", "user-b", "router marker tenant b", "# Runbook B"),
        )
        signed_tokens = tuple(_token(token_builder, tenant_id, user_id) for tenant_id, user_id, _, _ in tenants)
        for (tenant_id, user_id, query, markdown), token in zip(tenants, signed_tokens, strict=True):
            await _seed_engram(
                host=host,
                token=token,
                tenant_id=tenant_id,
                user_id=user_id,
                query=query,
                markdown=markdown,
            )

        router_config = RouterConfig.model_validate(
            {
                "router": {"tenants": ["tenant-a", "tenant-b"]},
                "memory": {"graph_first_retrieval": {"enabled": True}},
                "redis": {"enabled": False, "url": ""},
            }
        )
        set_core_config(router_config)
        # The explicit startup host bypasses service discovery; this test has
        # no Redis dependency or discovery stub.
        pool = BrainTransportPool(
            channel_config=router_config,
            configured_brain_host=host,
            resolved_brain_host=host,
        )
        # Preserve any pool previously installed by another test while using
        # the public installation path for this production consumer proof.
        monkeypatch.setattr(transport_pool, "_brain_transport_pool", None)
        install_brain_transport_pool(pool)

        read_config = BrainMemoryReadConfig(
            include_conversation_history=False,
            scope_path="docs.allowed",
            facts_limit=7,
        )
        for (tenant_id, _, query, _), token in zip(tenants, signed_tokens, strict=True):
            state = _state(token, tenant_id=tenant_id, query=query)
            result = await brain_memory_read_executor(state, read_config)
            markdown_values = result.get("engram_markdown")
            assert markdown_values == ["# Runbook A" if tenant_id == "tenant-a" else "# Runbook B"]
            explanation = result.get("_graph_first_retrieval_explanation")
            assert explanation == {
                "outcome": "context_applied",
                "source": "graph",
                "fallback": "none",
                "matched_ref_count": 1,
            }
        assert get_brain_transport_pool() is pool
        assert len(completed_reads) == 2
        peers = {peer for peer, _ in completed_reads}
        authorizations = [authorization for _, authorization in completed_reads]
        assert len(peers) == 1
        assert all(authorization.startswith("Bearer ") for authorization in authorizations)
        assert len(set(authorizations)) == 2
    finally:
        if pool is not None:
            await pool.close()
        reset_core_config()
        await server.stop(5.0)

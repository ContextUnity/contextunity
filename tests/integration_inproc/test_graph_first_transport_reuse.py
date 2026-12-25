"""Real Router memory reads reuse Brain transport across signed client facades."""

from __future__ import annotations

from uuid import uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import BrainClient, ContextToken, contextunit_pb2
from contextunity.core.search_cells import SearchScope
from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.cortex.compiler.platform_tools.brain import transport_pool
from contextunity.router.cortex.compiler.platform_tools.brain.read_memory import brain_memory_read_executor
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import BrainMemoryReadConfig
from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import (
    BrainTransportPool,
    get_brain_transport_pool,
    install_brain_transport_pool,
)

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.graph_first_support import curate_runbook, documentation_command, graph_state

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_TENANTS: tuple[tuple[str, str, str, str], ...] = (
    ("tenant-a", "user-a", "router marker tenant a", "# Runbook A"),
    ("tenant-b", "user-b", "router marker tenant b", "# Runbook B"),
)


_GRAPH_APPLIED = {"outcome": "context_applied", "source": "graph", "fallback": "none", "matched_ref_count": 1}


class _RecordingBrainService(BrainService):
    """Record the peer and bearer of every completed ``RetrieveContext``."""

    def __init__(self, storage: SqliteBrainStore, completed_reads: list[tuple[str, str]]) -> None:
        super().__init__(storage=storage)
        self._completed_reads = completed_reads

    async def RetrieveContext(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        response = await super().RetrieveContext(request, context)
        authorization = ""
        for key, value in context.invocation_metadata():
            if key == "authorization" and isinstance(value, str):
                authorization = value
                break
        self._completed_reads.append((context.peer(), authorization))
        return response


async def _seed_tenant(
    harness: BrainHarness, token: ContextToken, *, tenant_id: str, user_id: str, query: str, markdown: str
) -> None:
    """Write one tenant-owned Cell and Engram through the signed Brain SDK."""
    async with BrainClient(host=harness.address, token=token, tenant_id=tenant_id) as client:
        ingested = await client.ingest_document(
            command=documentation_command(
                tenant_id=tenant_id,
                user_id=user_id,
                source_path=f"docs/{tenant_id}.md",
                records={f"transport-reuse:{tenant_id}": (query, f"transport-reuse:{tenant_id}")},
                scope_path="docs.allowed",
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
        _ = await curate_runbook(client, cells[0].id, markdown)


def _router_config() -> RouterConfig:
    return RouterConfig.model_validate(
        {
            "router": {"tenants": ["tenant-a", "tenant-b"]},
            "memory": {"graph_first_retrieval": {"enabled": True}},
            "redis": {"enabled": False, "url": ""},
        }
    )


async def _read_memory(token: ContextToken, *, tenant_id: str, query: str) -> dict[str, object]:
    """Run the production memory reader on one ordinary Router graph state."""
    state = graph_state(token, tenant_id=tenant_id, trace_id=str(uuid4()), session_id=f"transport-reuse-{tenant_id}")
    state["metadata"] = {}
    state["_last_node"] = "brain_memory_read"
    state["dynamic"] = {"query": query}
    read_config = BrainMemoryReadConfig(include_conversation_history=False, scope_path="docs.allowed", facts_limit=7)
    return dict(await brain_memory_read_executor(state, read_config))


def _install_pool(monkeypatch: pytest.MonkeyPatch, host: str) -> BrainTransportPool:
    """Install a pool through the public path, preserving any previously installed one."""
    router_config = _router_config()
    set_core_config(router_config)
    # The explicit startup host bypasses service discovery; this test has
    # no Redis dependency or discovery stub.
    pool = BrainTransportPool(channel_config=router_config, configured_brain_host=host, resolved_brain_host=host)
    monkeypatch.setattr(transport_pool, "_brain_transport_pool", None)
    install_brain_transport_pool(pool)
    return pool


async def _seed_tenants(harness: BrainHarness) -> list[ContextToken]:
    """Seed both tenants and return the reader token of each, in ``_TENANTS`` order."""
    permissions = ("brain:read", "brain:write", "admin:write", "memory:read")
    tokens: list[ContextToken] = []
    for tenant_id, user_id, query, markdown in _TENANTS:
        token = harness.token(tenant=tenant_id, user_id=user_id, permissions=permissions)
        await _seed_tenant(harness, token, tenant_id=tenant_id, user_id=user_id, query=query, markdown=markdown)
        tokens.append(token)
    return tokens


def _engrams_without_views(base: BrainConfig) -> BrainConfig:
    return base.model_copy(
        update={
            "engrams": base.engrams.model_copy(update={"enabled": True}),
            "engram_view": base.engram_view.model_copy(update={"enabled": False}),
        }
    )


@pytest.mark.asyncio
async def test_router_memory_reads_reuse_localhost_brain_transport_with_distinct_authority(
    brain_permission_config: BrainConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C10/G3: real Router reads reuse one Brain connection without sharing auth.

    Sensitivity: constructing a new transport per lease changes the observed
    server peer; reusing one client's authorization returns the wrong tenant's
    data or fails the second read. Focused pool tests separately prove facade
    identity, target separation, retryable creation failure, and drain.
    """
    completed: list[tuple[str, str]] = []
    async with BrainHarness(
        config=_engrams_without_views(brain_permission_config),
        service_factory=lambda storage: _RecordingBrainService(storage, completed),
    ) as harness:
        tokens = await _seed_tenants(harness)
        pool = _install_pool(monkeypatch, harness.address)
        try:
            for (tenant_id, _, query, markdown), token in zip(_TENANTS, tokens, strict=True):
                result = await _read_memory(token, tenant_id=tenant_id, query=query)
                assert result.get("engram_markdown") == [markdown]
                assert result.get("_graph_first_retrieval_explanation") == _GRAPH_APPLIED
            assert get_brain_transport_pool() is pool
            assert len(completed) == 2
            assert len({peer for peer, _ in completed}) == 1
            bearers = [authorization for _, authorization in completed]
            assert all(bearer.startswith("Bearer ") for bearer in bearers)
            assert len(set(bearers)) == 2
        finally:
            await pool.close()
            reset_core_config()

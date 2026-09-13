"""Focused graph-first Router tests at the public Brain SDK boundary."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Never
from uuid import UUID

import pytest
from contextunity.core.cell_edges import CellGraphTraversal, TraverseCellGraphInput
from contextunity.core.context_retrieval import (
    FactProjection,
    MarkdownContextItem,
    RetrieveContextBudget,
    RetrieveContextExplanation,
    RetrieveContextRequest,
    RetrieveContextResult,
    ViewContextItem,
)
from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)
from contextunity.core.engram_view import EngramViewLine
from contextunity.core.engrams import EngramQuery, EngramRecord
from contextunity.core.search_cells import (
    RetrievalStrategy,
    SearchCellsGateOffError,
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.udb import FaultOccurrence

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.core.config.models import GraphFirstRetrievalSettings
from contextunity.router.cortex import fault_spool, udb_recovery
from contextunity.router.cortex.compiler.platform_tools.brain import read_memory
from contextunity.router.cortex.compiler.platform_tools.brain.graph_first import (
    retrieve_graph_first_memory,
)
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import BrainMemoryReadConfig
from contextunity.router.cortex.types import GraphState

from .brain_executor_protocol_support import BrainSdkProtocolDefaults


class GraphFirstBrainDouble(BrainSdkProtocolDefaults):
    """Public SDK double recording composite and legacy primitive read calls."""

    def __init__(
        self,
        results: tuple[RetrieveContextResult, ...],
        *,
        search_result: SearchCellsResult | None = None,
    ) -> None:
        self.results = list(results)
        self.search_result = search_result or SearchCellsResult(
            cells=(),
            summary=SearchCellsSummary(
                decision="applied", effective_scope=SearchScope(mode="tenant")
            ),
        )
        self.retrieve_requests: list[RetrieveContextRequest] = []
        self.primitive_calls: list[str] = []

    async def retrieve_context(self, request: RetrieveContextRequest) -> RetrieveContextResult:
        self.retrieve_requests.append(request)
        return self.results.pop(0)

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        metadata_filter: SearchCellsMetadataFilter | None = None,
        limit: int = 10,
        retrieval_strategy: RetrievalStrategy = "semantic",
    ) -> SearchCellsResult:
        del tenant_id, query_text, scope, source_types, metadata_filter, limit, retrieval_strategy
        self.primitive_calls.append("search_cells")
        return self.search_result

    def query_engrams(self, query: EngramQuery | None = None) -> AsyncIterator[EngramRecord]:
        del query
        self.primitive_calls.append("query_engrams")
        raise AssertionError("graph-first must not call primitive Engram reads")

    async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> CellGraphTraversal:
        del request
        self.primitive_calls.append("traverse_cell_graph")
        raise AssertionError("graph-first must not call primitive graph reads")

    async def resolve_engrams_by_evidence_refs(
        self, request: ResolveEngramsByEvidenceRefsRequest
    ) -> ResolveEngramsByEvidenceRefsResult:
        del request
        self.primitive_calls.append("resolve_engrams_by_evidence_refs")
        raise AssertionError("graph-first must not call primitive resolver reads")


def _settings(**updates: object) -> GraphFirstRetrievalSettings:
    return GraphFirstRetrievalSettings(
        enabled=True,
        max_cells=2,
        max_engrams=3,
        max_graph_hops=2,
        vector_fallback_limit=4,
        rrf_enabled=True,
        rrf_k=17,
    ).model_copy(update=updates)


def _explanation() -> RetrieveContextExplanation:
    return RetrieveContextExplanation(
        outcome="context_applied",
        source="graph_then_vector",
        fallback="vector_once",
        matched_ref_count=3,
    )


def _applied_result() -> RetrieveContextResult:
    return RetrieveContextResult(
        decision="applied",
        items=(
            ViewContextItem(
                kind="view",
                engram_id=UUID("10000000-0000-4000-8000-000000000001"),
                revision=2,
                source_hash="a" * 64,
                parent_content_hash="b" * 64,
                view_content_hash="c" * 64,
                lines=(
                    EngramViewLine(line_id="summary-1", text="View line one"),
                    EngramViewLine(line_id="summary-2", text="View line two"),
                ),
            ),
            MarkdownContextItem(
                kind="markdown",
                engram_id=UUID("10000000-0000-4000-8000-000000000002"),
                revision=1,
                source_hash="d" * 64,
                parent_content_hash="e" * 64,
                text="# Canonical Markdown",
            ),
        ),
        facts=(FactProjection(key="runbook", value="safe fact"),),
        explanation=_explanation(),
    )


def _state() -> GraphState:
    token = ContextToken(
        token_id="token-acme",
        user_id="user-a",
        agent_id="agent-a",
        permissions=("brain:read", "memory:read"),
        allowed_tenants=("acme",),
    )
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": "acme",
        "session_id": "",
        "platform": "test",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": "10000000-0000-4000-8000-000000000001",
        "_start_ts": 0.0,
        "__token__": token,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "memory-node",
        "_raw_output": "",
        "dynamic": {"query": "authorized runbook"},
    }


def _enable_graph_first(settings: GraphFirstRetrievalSettings | None = None) -> None:
    set_core_config(
        RouterConfig.model_validate(
            {
                "router": {"tenants": ["acme"]},
                "memory": {
                    "graph_first_retrieval": (settings or _settings()).model_dump(mode="json"),
                    "udb": {"enabled": True, "fault_spool_enabled": True},
                },
            }
        )
    )


@pytest.mark.asyncio
async def test_graph_first_maps_composite_context_and_exact_budget_without_primitives() -> None:
    scope = SearchScope(mode="exact", path="system")
    client = GraphFirstBrainDouble((_applied_result(),))

    result = await retrieve_graph_first_memory(
        client,
        tenant_id="acme",
        query_text="authorized runbook",
        scope=scope,
        settings=_settings(),
        facts_limit=7,
    )

    assert result.markdown == ("View line one\nView line two", "# Canonical Markdown")
    assert result.raw_facts == {"runbook": "safe fact"}
    assert result.explanation == _explanation()
    assert client.retrieve_requests == [
        RetrieveContextRequest(
            query_text="authorized runbook",
            scope=scope,
            budget=RetrieveContextBudget(
                max_keyword_cells=2,
                max_semantic_cells=4,
                max_engrams=3,
                max_graph_hops=2,
                max_facts=7,
                rrf_enabled=True,
                rrf_k=17,
                max_context_bytes=65_536,
            ),
        )
    ]
    assert client.primitive_calls == []


@pytest.mark.asyncio
async def test_enabled_memory_read_uses_composite_result_and_exact_cache_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope = SearchScope(mode="exact", path="system")
    client = GraphFirstBrainDouble((_applied_result(),))

    def get_client(tenant_id: str, access_token: ContextToken) -> GraphFirstBrainDouble:
        del tenant_id, access_token
        return client

    _enable_graph_first()
    monkeypatch.setattr(read_memory, "_get_brain_client", get_client)
    state = _state()
    config = BrainMemoryReadConfig(
        scope_path="system", include_conversation_history=False, facts_limit=7
    )
    try:
        first = await read_memory.brain_memory_read_executor(state, config)
        state["memory"] = first
        second = await read_memory.brain_memory_read_executor(state, config)
    finally:
        reset_core_config()

    assert first["facts"] == {"runbook": "safe fact"}
    assert first["engram_markdown"] == ["View line one\nView line two", "# Canonical Markdown"]
    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert client.retrieve_requests[0].scope == scope
    assert client.retrieve_requests[0].budget.max_facts == 7
    assert client.primitive_calls == []


@pytest.mark.asyncio
async def test_enabled_memory_gate_off_stays_terminal_without_udb_reporting(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client = GraphFirstBrainDouble(
        (
            RetrieveContextResult(
                decision="gate_off",
                items=(),
                facts=(),
                explanation=RetrieveContextExplanation(
                    outcome="no_evidence", source="graph", fallback="none", matched_ref_count=0
                ),
            ),
        )
    )

    def get_client(tenant_id: str, access_token: ContextToken) -> GraphFirstBrainDouble:
        del tenant_id, access_token
        return client

    factory_calls: list[str] = []
    delivery_calls: list[FaultOccurrence] = []

    def unexpected_factory(tenant_id: str) -> None:
        factory_calls.append(tenant_id)
        return None

    async def unexpected_delivery(client: object | None, occurrence: FaultOccurrence) -> Never:
        del client
        delivery_calls.append(occurrence)
        raise AssertionError("C0-on gate-off must not deliver UDB fault evidence")

    monkeypatch.chdir(tmp_path)
    fault_spool.reset_router_fault_spool()
    _enable_graph_first()
    monkeypatch.setattr(read_memory, "_get_brain_client", get_client)
    monkeypatch.setattr(udb_recovery, "get_router_udb_client_for_tenant", unexpected_factory)
    monkeypatch.setattr(udb_recovery, "report_or_spool_occurrence_delivery", unexpected_delivery)
    spool = fault_spool.get_router_fault_spool()
    try:
        with pytest.raises(SearchCellsGateOffError):
            await read_memory.brain_memory_read_executor(
                _state(), BrainMemoryReadConfig(include_conversation_history=False)
            )
    finally:
        fault_spool.reset_router_fault_spool()
        reset_core_config()

    assert len(client.retrieve_requests) == 1
    assert client.primitive_calls == []
    assert factory_calls == []
    assert delivery_calls == []
    assert spool.status().pending_count == 0
    assert spool.inspect(limit=10) == []


@pytest.mark.asyncio
async def test_graph_first_feature_off_keeps_existing_local_search_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = GraphFirstBrainDouble(())

    def get_client(tenant_id: str, access_token: ContextToken) -> GraphFirstBrainDouble:
        del tenant_id, access_token
        return client

    set_core_config(RouterConfig.model_validate({"router": {"tenants": ["acme"]}}))
    monkeypatch.setattr(read_memory, "_get_brain_client", get_client)
    try:
        result = await read_memory.brain_memory_read_executor(
            _state(), BrainMemoryReadConfig(include_conversation_history=False)
        )
    finally:
        reset_core_config()

    assert result["facts"] == {}
    assert client.retrieve_requests == []
    assert client.primitive_calls == ["search_cells"]


@pytest.mark.asyncio
async def test_memory_cache_identity_changes_with_graph_first_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = GraphFirstBrainDouble((_applied_result(), _applied_result()))

    def get_client(tenant_id: str, access_token: ContextToken) -> GraphFirstBrainDouble:
        del tenant_id, access_token
        return client

    _enable_graph_first()
    monkeypatch.setattr(read_memory, "_get_brain_client", get_client)
    state = _state()
    state["memory"] = {"engram_markdown": ["prior result"]}
    config = BrainMemoryReadConfig(include_conversation_history=False, facts_limit=7)
    try:
        first = await read_memory.brain_memory_read_executor(state, config)
        state["memory"] = first
        set_core_config(
            RouterConfig.model_validate(
                {
                    "router": {"tenants": ["acme"]},
                    "memory": {
                        "graph_first_retrieval": _settings(rrf_enabled=False).model_dump(
                            mode="json"
                        ),
                        "udb": {"enabled": True, "fault_spool_enabled": True},
                    },
                }
            )
        )
        second = await read_memory.brain_memory_read_executor(state, config)
    finally:
        reset_core_config()

    assert first["cache_hit"] is False
    assert second["cache_hit"] is False
    assert len(client.retrieve_requests) == 2
    assert client.retrieve_requests[0].budget.rrf_enabled is True
    assert client.retrieve_requests[1].budget.rrf_enabled is False
    assert client.primitive_calls == []

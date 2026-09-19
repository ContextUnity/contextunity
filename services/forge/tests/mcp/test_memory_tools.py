"""Focused MCP memory caller, redaction, authorization, and cleanup contracts."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

import httpx
import pytest
from contextunity.core.context_retrieval import (
    RetrieveContextBudget,
    RetrieveContextExplanation,
    RetrieveContextRequest,
    RetrieveContextResult,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import (
    CellKind,
    RetrievalStrategy,
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsProtocolError,
    SearchCellsRequest,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict
from fastmcp import FastMCP
from fastmcp.client import Client
from fastmcp.exceptions import ToolError

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string
from contextunity.forge.lab import brain_client
from contextunity.forge.lab.core.exceptions import ForgeBrainDependencyTimeoutError
from contextunity.forge.lab.mcp.tools import memory
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware

_SCOPE = SearchScope(mode="descendants", path="project.notes", max_depth=2)
_SEARCH = SearchCellsRequest(
    tenant_id="tenant-a",
    query_text="operator policy",
    scope=_SCOPE,
    cell_kinds=("concept", "fact"),
    source_types=("manual", "runbook"),
    metadata_filter=SearchCellsMetadataFilter(service="brain", source_key_prefix="guide/"),
    limit=2,
    retrieval_strategy="keyword",
)
_RETRIEVE = RetrieveContextRequest(
    query_text="operator policy",
    scope=_SCOPE,
    budget=RetrieveContextBudget(max_keyword_cells=7, max_semantic_cells=3, max_engrams=2),
)
_RAW_SENTINELS = (
    "raw-markdown-must-not-render",
    "raw-fact-must-not-render",
    "private-fact-key",
    "123e4567-e89b-12d3-a456-426614174000",
    "a" * 64,
    "b" * 64,
)


def _search_result(*, content: str = "authorized cell") -> SearchCellsResult:
    return SearchCellsResult(
        cells=tuple(
            SearchCell(
                id=cell_id,
                tenant_id="tenant-a",
                cell_kind="concept",
                content=content,
                score=score,
                source_type="manual",
                scope_path="project.notes",
            )
            for cell_id, score in (("cell-second", 0.9), ("cell-first", 0.7))
        ),
        summary=SearchCellsSummary(
            decision="applied",
            effective_scope=_SCOPE,
            ranking_mode="lexical",
            degraded_reason="embedding_unavailable",
        ),
    )


def _retrieval_result(
    *,
    outcome: Literal["context_applied", "degraded", "no_evidence"] = "context_applied",
    vector: bool = False,
    decision: Literal["applied", "gate_off"] = "applied",
) -> RetrieveContextResult:
    contains_context = decision == "applied" and outcome == "context_applied"
    return RetrieveContextResult.model_validate(
        {
            "decision": decision,
            "items": [
                {
                    "kind": "markdown",
                    "engram_id": _RAW_SENTINELS[3],
                    "revision": 1,
                    "source_hash": _RAW_SENTINELS[4],
                    "parent_content_hash": _RAW_SENTINELS[5],
                    "text": _RAW_SENTINELS[0],
                }
            ]
            if contains_context
            else [],
            "facts": [{"key": _RAW_SENTINELS[2], "value": _RAW_SENTINELS[1]}]
            if contains_context
            else [],
            "explanation": {
                "outcome": outcome,
                "source": "graph_then_vector" if vector else "graph",
                "fallback": "vector_once" if vector else "none",
                "matched_ref_count": 1 if contains_context else 0,
            },
        }
    )


class _Brain:
    def __init__(self) -> None:
        self.search_result = _search_result()
        self.retrieval_result = _retrieval_result()
        self.search_requests: list[SearchCellsRequest] = []
        self.retrieval_requests: list[RetrieveContextRequest] = []
        self.events: list[str] = []
        self.bearers: list[str | None] = []
        self.failure: BaseException | None = None
        self.hold = False
        self.started = asyncio.Event()

    async def _invoke(self, operation: str) -> None:
        self.events.append(operation)
        self.started.set()
        if self.failure is not None:
            raise self.failure
        if self.hold:
            await asyncio.Event().wait()

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        cell_kinds: tuple[CellKind, ...],
        source_types: tuple[str, ...],
        metadata_filter: SearchCellsMetadataFilter,
        limit: int,
        retrieval_strategy: RetrievalStrategy,
    ) -> SearchCellsResult:
        self.search_requests.append(
            SearchCellsRequest(
                tenant_id=tenant_id,
                query_text=query_text,
                scope=scope,
                cell_kinds=cell_kinds,
                source_types=source_types,
                metadata_filter=metadata_filter,
                limit=limit,
                retrieval_strategy=retrieval_strategy,
            )
        )
        await self._invoke("search")
        return self.search_result

    async def retrieve_context(self, request: RetrieveContextRequest) -> RetrieveContextResult:
        self.retrieval_requests.append(request)
        await self._invoke("retrieve")
        return self.retrieval_result

    async def close(self) -> None:
        self.events.append("close")


@pytest.fixture
def brain(monkeypatch: pytest.MonkeyPatch) -> _Brain:
    client = _Brain()

    def factory(*, label: str) -> _Brain:
        assert label == "memory"
        client.events.append("open")
        client.bearers.append(resolve_operator_bearer_string())
        return client

    monkeypatch.setattr(memory, "brain_client_from_operator_bearer", factory)
    return client


def _server() -> FastMCP:
    server = FastMCP("memory-test")
    server.add_middleware(ContextUnityMcpErrorMiddleware())
    memory.register(server)
    return server


@pytest.mark.asyncio
async def test_search_forwards_canonical_fields_and_preserves_order_and_terminal_summary(
    brain: _Brain,
) -> None:
    async with Client(_server()) as client:
        result = await client.call_tool(
            "search_cells", {"request": _SEARCH.model_dump(mode="json")}
        )

    assert brain.search_requests == [_SEARCH]
    assert brain.events == ["open", "search", "close"]
    assert result.structured_content == {
        "result": [
            *(
                {"kind": "cell", "cell": cell.model_dump(mode="json")}
                for cell in brain.search_result.cells
            ),
            {"kind": "summary", "summary": brain.search_result.summary.model_dump(mode="json")},
        ]
    }
    assert not brain.retrieval_requests


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["applied", "gate_off"])
async def test_search_empty_result_retains_the_canonical_terminal_decision(
    brain: _Brain,
    decision: Literal["applied", "gate_off"],
) -> None:
    brain.search_result = SearchCellsResult(
        cells=(),
        summary=SearchCellsSummary(
            decision=decision,
            effective_scope=_SCOPE if decision == "applied" else None,
        ),
    )
    async with Client(_server()) as client:
        result = await client.call_tool(
            "search_cells", {"request": _SEARCH.model_dump(mode="json")}
        )

    assert result.structured_content == {
        "result": [
            {"kind": "summary", "summary": brain.search_result.summary.model_dump(mode="json")},
        ]
    }
    assert brain.events == ["open", "search", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome,vector,decision",
    [
        ("context_applied", False, "applied"),
        ("context_applied", True, "applied"),
        ("degraded", True, "applied"),
        ("no_evidence", True, "applied"),
        ("no_evidence", False, "gate_off"),
    ],
)
async def test_retrieve_exposes_only_the_canonical_redacted_explanation(
    brain: _Brain,
    outcome: Literal["context_applied", "degraded", "no_evidence"],
    vector: bool,
    decision: Literal["applied", "gate_off"],
) -> None:
    brain.retrieval_result = _retrieval_result(outcome=outcome, vector=vector, decision=decision)
    async with Client(_server()) as client:
        result = await client.call_tool(
            "retrieve_context_explanation",
            {"request": _RETRIEVE.model_dump(mode="json")},
        )

    assert brain.retrieval_requests == [_RETRIEVE]
    assert brain.events == ["open", "retrieve", "close"]
    assert not brain.search_requests
    assert result.structured_content == brain.retrieval_result.explanation.model_dump(mode="json")
    rendered = json.dumps(result.structured_content) + str(result.content)
    for sentinel in (*_RAW_SENTINELS, "items", "facts"):
        assert sentinel not in rendered


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_name,change",
    [
        ("search_cells", {"limit": 0}),
        ("search_cells", {"limit": 101}),
        ("search_cells", {"scope": {"mode": "tenant", "path": "project"}}),
        ("search_cells", {"scope": {"mode": "descendants", "path": "project"}}),
        ("search_cells", {"source_types": [""]}),
        ("search_cells", {"source_types": ["x" * 129]}),
        ("search_cells", {"query_text": "x" * 8193}),
        ("search_cells", {"alias": "legacy"}),
        ("retrieve_context_explanation", {"tenant_id": "foreign"}),
        ("retrieve_context_explanation", {"budget": {"max_semantic_cells": 101}}),
        ("retrieve_context_explanation", {"budget": {"max_graph_hops": True}}),
        ("retrieve_context_explanation", {"budget": {"max_graph_hops": "2"}}),
        ("retrieve_context_explanation", {"budget": {"max_graph_hops": 2.0}}),
        ("retrieve_context_explanation", {"budget": {"rrf_enabled": 1}}),
        (
            "retrieve_context_explanation",
            {
                "scope": {"mode": "descendants", "path": "project", "max_depth": True},
            },
        ),
        ("retrieve_context_explanation", {"scope": {"mode": "exact"}}),
        ("retrieve_context_explanation", {"query_text": " "}),
    ],
)
async def test_invalid_dto_is_rejected_before_client_construction(
    brain: _Brain,
    tool_name: str,
    change: JsonDict,
) -> None:
    request = _SEARCH if tool_name == "search_cells" else _RETRIEVE
    async with Client(_server()) as client:
        with pytest.raises(ToolError):
            await client.call_tool(tool_name, {"request": request.model_dump(mode="json") | change})
    assert brain.events == []


@pytest.mark.asyncio
async def test_search_response_budget_counts_utf8_and_rejects_before_exposure(
    brain: _Brain,
) -> None:
    brain.search_result = _search_result(content="я" * (24 * 1024))
    async with Client(_server()) as client:
        with pytest.raises(ToolError) as raised:
            await client.call_tool("search_cells", {"request": _SEARCH.model_dump(mode="json")})
    assert "FORGE_MEMORY_RESPONSE_TOO_LARGE" in str(raised.value)
    assert "я" not in str(raised.value)
    assert brain.events == ["open", "search", "close"]


@pytest.mark.asyncio
async def test_retrieval_budget_applies_to_explanation_only(brain: _Brain) -> None:
    result = await memory.retrieve_context_explanation(_RETRIEVE)
    assert isinstance(result, RetrieveContextExplanation)
    assert result is brain.retrieval_result.explanation
    assert len(result.model_dump_json().encode()) < 96 * 1024
    assert brain.retrieval_result.items and brain.retrieval_result.facts


@pytest.mark.asyncio
@pytest.mark.parametrize("overage", [-1, 0, 1])
async def test_search_http_response_budget_enforces_exact_utf8_byte_boundaries(
    brain: _Brain,
    monkeypatch: pytest.MonkeyPatch,
    overage: int,
) -> None:
    from contextunity.forge.mcp import server as server_module

    def verify(bearer: str | None) -> ContextToken | None:
        if bearer == "brain-reader":
            return ContextToken(token_id="reader", permissions=(Permissions.BRAIN_READ,))
        return None

    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncGenerator[None]:
        yield

    cell = SearchCell(
        id="cell",
        tenant_id="tenant-a",
        cell_kind="fact",
        content="",
        score=1,
        source_type="manual",
    )
    summary = SearchCellsSummary(decision="applied", effective_scope=_SCOPE)
    cell_payload = cell.model_dump(mode="json")
    expected = {
        "result": [
            {"kind": "cell", "cell": cell_payload},
            {"kind": "summary", "summary": summary.model_dump(mode="json")},
        ]
    }
    envelope_bytes = len(json.dumps(expected, separators=(",", ":"), ensure_ascii=False).encode())
    content_bytes = 96 * 1024 - envelope_bytes + overage
    multibyte_count, ascii_count = divmod(content_bytes, len("я".encode("utf-8")))
    content = "я" * multibyte_count + "x" * ascii_count
    assert len(content.encode("utf-8")) == content_bytes
    assert len(content) < content_bytes
    cell_payload["content"] = content
    assert (
        len(json.dumps(expected, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        == 96 * 1024 + overage
    )
    populated = cell.model_copy(update={"content": content})
    brain.search_result = SearchCellsResult(cells=(populated,), summary=summary)
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", verify)
    monkeypatch.setattr(server_module.mcp, "_lifespan", lifespan)
    app = server_module.mcp.http_app(stateless_http=True, json_response=True)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={
                "accept": "application/json, text/event-stream",
                "authorization": "Bearer brain-reader",
            },
        ) as client,
    ):
        response = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "search_cells",
                    "arguments": {"request": _SEARCH.model_dump(mode="json")},
                },
            },
        )
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    if overage > 0:
        assert result["isError"] is True
        assert "FORGE_MEMORY_RESPONSE_TOO_LARGE" in response.text
        assert "я" not in response.text
        assert "structuredContent" not in result
    else:
        assert result.get("isError", False) is False
        assert result["structuredContent"] == expected
        assert (
            len(
                json.dumps(
                    result["structuredContent"], separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8")
            )
            == 96 * 1024 + overage
        )
    assert brain.search_requests == [_SEARCH]
    assert brain.bearers == ["brain-reader"]
    assert brain.events == ["open", "search", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["search", "retrieve"])
async def test_rpc_failure_closes_then_propagates_without_retry(
    brain: _Brain, operation: str
) -> None:
    failure = PlatformServiceError("Brain unavailable")
    brain.failure = failure
    with pytest.raises(PlatformServiceError) as raised:
        if operation == "search":
            await memory.search_cells(_SEARCH)
        else:
            await memory.retrieve_context_explanation(_RETRIEVE)
    assert raised.value is failure
    assert brain.events == ["open", operation, "close"]


@pytest.mark.asyncio
async def test_sdk_stream_rejection_closes_without_partial_cells(brain: _Brain) -> None:
    brain.failure = SearchCellsProtocolError(("missing_summary",))
    with pytest.raises(SearchCellsProtocolError):
        await memory.search_cells(_SEARCH)
    assert brain.events == ["open", "search", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["search", "retrieve"])
async def test_timeout_uses_existing_typed_error_and_closes(
    brain: _Brain,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    monkeypatch.setattr(brain_client, "_MCP_BRAIN_INTERACTION_TIMEOUT_SECONDS", 0.01)
    brain.hold = True
    with pytest.raises(ForgeBrainDependencyTimeoutError):
        if operation == "search":
            await memory.search_cells(_SEARCH)
        else:
            await memory.retrieve_context_explanation(_RETRIEVE)
    assert brain.events[:2] == ["open", operation]
    assert brain.events[2:] and set(brain.events[2:]) == {"close"}


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["search", "retrieve"])
async def test_cancellation_closes_and_reraises_cancelled_error(
    brain: _Brain, operation: str
) -> None:
    brain.hold = True
    call = (
        memory.search_cells(_SEARCH)
        if operation == "search"
        else memory.retrieve_context_explanation(_RETRIEVE)
    )
    task = asyncio.create_task(call)
    await brain.started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert brain.events[:2] == ["open", operation]
    assert brain.events[2:] and set(brain.events[2:]) == {"close"}


@pytest.mark.asyncio
async def test_both_transports_register_exact_read_only_memory_tools() -> None:
    from contextunity.forge.mcp.server import local_mcp, mcp

    expected = {
        "search_cells": (
            "Search scoped Cells and return canonical cells followed by one terminal summary."
        ),
        "retrieve_context_explanation": (
            "Explain graph-first retrieval and its single vector fallback without content or refs."
        ),
    }
    for server in (mcp, local_mcp):
        tools = {tool.name: tool for tool in await server.list_tools()}
        for name, description in expected.items():
            tool = tools[name]
            assert tool.description == description
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint
            assert tool.annotations.destructive_hint is False
            assert tool.annotations.idempotent_hint
            assert tool.annotations.open_world_hint is False
        assert {
            "traverse_cell_graph",
            "get_engram_view",
            "focus_engram_view",
            "expand_engram_view",
        } <= tools.keys()
    assert not any(
        isinstance(middleware, mcp_auth.ForgeMcpAuthMiddleware)
        for middleware in local_mcp.middleware
    )


@pytest.mark.asyncio
async def test_http_dispatch_enforces_brain_read_forwards_bearer_and_keeps_unknown_closed(
    brain: _Brain,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import server as server_module

    def verify(bearer: str | None) -> ContextToken | None:
        if bearer == "brain-reader":
            return ContextToken(token_id="reader", permissions=(Permissions.BRAIN_READ,))
        if bearer == "admin-reader":
            return ContextToken(token_id="admin", permissions=(Permissions.ADMIN_READ,))
        return None

    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncGenerator[None]:
        yield

    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", verify)
    monkeypatch.setattr(server_module.mcp, "_lifespan", lifespan)
    app = server_module.mcp.http_app(stateless_http=True, json_response=True)
    headers = {"accept": "application/json, text/event-stream"}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers=headers,
        ) as client,
    ):
        for tool_name, request in (
            ("search_cells", _SEARCH),
            ("retrieve_context_explanation", _RETRIEVE),
        ):
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": {"request": request.model_dump(mode="json")},
                },
            }
            for bearer in (None, "invalid", "admin-reader"):
                rejected = await client.post(
                    "/mcp",
                    json=payload,
                    headers={"authorization": f"Bearer {bearer}"} if bearer else {},
                )
                assert rejected.status_code == 200, rejected.text
                assert rejected.json()["result"]["isError"] is True
                assert brain.events == []
            accepted = await client.post(
                "/mcp", json=payload, headers={"authorization": "Bearer brain-reader"}
            )
            assert accepted.status_code == 200, accepted.text
            assert not accepted.json()["result"].get("isError", False), accepted.text
            assert brain.events == [
                "open",
                "search" if tool_name == "search_cells" else "retrieve",
                "close",
            ]
            assert brain.bearers[-1] == "brain-reader"
            if tool_name == "retrieve_context_explanation":
                assert accepted.json()["result"][
                    "structuredContent"
                ] == brain.retrieval_result.explanation.model_dump(mode="json")
                for sentinel in _RAW_SENTINELS:
                    assert sentinel not in accepted.text
            brain.events.clear()
        unknown = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "memory_write", "arguments": {}},
            },
            headers={"authorization": "Bearer brain-reader"},
        )
        assert unknown.json()["result"]["isError"] is True
        assert "not authorized for HTTP transport" in unknown.text
        assert brain.events == []

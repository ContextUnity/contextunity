"""Compositional Router → SDK → Brain → SQLite scope retrieval."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.brain.core.config.main import BrainConfig
from contextunity.brain.core.config.main import set_core_config as set_brain_config
from contextunity.brain.service.handlers.cell_search import CellSearchHandlersMixin
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, contextunit_pb2
from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin

from contextunity.router.cortex.compiler.platform_tools.brain import read_search
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import BrainSearchConfig


class _Embedder:
    async def embed_query_async(self, _text: str) -> list[float]:
        return [0.0] * 8


class _CellService(CellSearchHandlersMixin):
    def __init__(self, store: SqliteBrainStore) -> None:
        self.storage = store
        self.embedder = _Embedder()


class _HandlerStub:
    def __init__(self, service: _CellService) -> None:
        self._service = service

    async def SearchCells(self, request: object, *, metadata: object):
        del metadata
        assert isinstance(request, contextunit_pb2.ContextUnit)
        async for response in self._service.SearchCells(request, SimpleNamespace()):
            yield response


@pytest.mark.asyncio
async def test_scope_path_retrieval_real_sdk_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SqliteBrainStore(db_path=tmp_path / "scope-router.sqlite3", vector_dim=8)
    try:
        for cell_id, scope_path in (
            ("root", "system.blueprints"),
            ("child", "system.blueprints.router"),
            ("outside", "system.other"),
        ):
            await store.upsert_cell(
                tenant_id="tenant-a",
                cell_id=cell_id,
                cell_kind="chunk",
                content=f"router scope marker {cell_id}",
                source_type="default",
                scope_path=scope_path,
                visibility="tenant",
            )

        token = ContextToken(
            token_id="router-scope",
            permissions=("brain:read",),
            allowed_tenants=("tenant-a",),
            user_id="user-a",
            agent_id="router-agent",
        )
        from contextunity.brain.service.handlers import cell_search

        monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
        set_brain_config(
            BrainConfig(
                embeddings={
                    "dimension": 8,
                    "provider": "deterministic",
                    "space_id": "deterministic-test",
                },
                postgres={"vector_dim": 8},
                debug=True,
                scope_paths={"enabled": True, "max_depth": 4},
            )
        )
        client = KnowledgeMixin()
        client._stub = _HandlerStub(_CellService(store))
        client._cu_pb2 = contextunit_pb2
        client._get_metadata = lambda: ()
        monkeypatch.setattr(read_search, "_get_brain_client", lambda _tenant, _token: client)

        result = await read_search.brain_search_executor(
            {
                "tenant_id": "tenant-a",
                "__token__": token,
                "trace_id": "10000000-0000-4000-8000-000000000001",
                "dynamic": {"query": "router scope marker"},
            },
            BrainSearchConfig(
                top_k=10,
                collection="default",
                scope_path="system.blueprints",
                scope_match="exact",
                max_depth=0,
            ),
        )

        assert [item.id for item in result["results"]] == ["root"]
        assert result["scope_policy_decision"] == "applied"
        assert result["scope_policy_max_depth"] == 0
    finally:
        await store.close()

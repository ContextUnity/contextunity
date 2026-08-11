"""Behavioral tests for Brain platform tool executors.

Uses a FakeBrainClient (satisfies _BrainClientProtocol) to test
executor logic: query extraction, tenant isolation, security guards,
content serialization — without gRPC or mocks.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TypedDict
from uuid import UUID

import pytest
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    ConversationKind,
    ConversationProjection,
    ConversationRecord,
    ConversationRole,
    conversation_record_to_wire,
)
from contextunity.core.search_cells import (
    CellKind,
    SearchCell,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.router.cortex.compiler.platform_tools.brain.executors import (
    brain_memory_read_executor,
    brain_memory_write_executor,
    brain_search_executor,
    brain_traverse_cell_graph_executor,
    brain_upsert_executor,
)
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainMemoryReadConfig,
    BrainMemoryWriteConfig,
    BrainSearchConfig,
    BrainTraverseCellGraphConfig,
    BrainUpsertConfig,
)

# ── Fake BrainClient ──────────────────────────────────────────────────────


class _UpsertCall(TypedDict):
    tenant_id: str
    cell_kind: CellKind
    content: str
    source_type: str
    metadata: JsonDict | None


class FakeBrainClient:
    """In-memory brain client satisfying _BrainClientProtocol."""

    def __init__(self):
        self.search_calls: list[dict] = []
        self.upsert_calls: list[_UpsertCall] = []
        self.append_conversation_record_calls: list[dict] = []
        self.query_conversation_history_calls: list[dict] = []
        self.query_cells_calls: list[dict] = []
        self.traverse_calls: list[object] = []
        self._docs: list[SearchCell] = []
        self._conversation_records: list[ConversationRecord] = []
        self._fact_cells: list[dict] = []

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        limit: int = 10,
    ) -> SearchCellsResult:
        self.search_calls.append(
            {
                "tenant_id": tenant_id,
                "query_text": query_text,
                "limit": limit,
                "source_types": source_types,
                "scope": scope,
            }
        )
        return SearchCellsResult(
            cells=tuple(self._docs[:limit]),
            summary=SearchCellsSummary(decision="applied", effective_scope=scope),
        )

    async def upsert_cell(
        self,
        *,
        cell_kind: CellKind,
        content: str,
        tenant_id: str,
        source_type: str = "manual",
        metadata: JsonDict | None = None,
    ) -> ContextUnitPayload:
        self.upsert_calls.append(
            {
                "tenant_id": tenant_id,
                "cell_kind": cell_kind,
                "content": content,
                "source_type": source_type,
                "metadata": metadata,
            }
        )
        return {"id": "doc-001"}

    async def append_conversation_record(
        self,
        *,
        record_id: UUID,
        tenant_id: str,
        user_id: str,
        session_id: str | None,
        role: ConversationRole,
        kind: ConversationKind,
        content: str,
        content_hash: str,
        source_hash: str,
        graph_run_id: UUID | None,
        idempotency_key: str,
        metadata=None,
    ) -> ConversationAppendReceipt:
        self.append_conversation_record_calls.append(
            {
                "record_id": record_id,
                "tenant_id": tenant_id,
                "user_id": user_id,
                "content": content,
                "session_id": session_id,
            }
        )
        return ConversationAppendReceipt(
            record_id=record_id,
            outcome="created",
            content_hash=content_hash,
            source_hash=source_hash,
        )

    async def query_conversation_history(
        self,
        *,
        tenant_id: str,
        projection: ConversationProjection,
        user_id: str | None = None,
        session_id: str | None = None,
        graph_run_id: UUID | None = None,
        older_than_days: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ConversationRecord]:
        self.query_conversation_history_calls.append(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "projection": projection,
                "limit": limit,
            }
        )
        return self._conversation_records[:limit]

    async def query_cells(
        self,
        *,
        tenant_id: str | None = None,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: dict | None = None,
        limit: int = 10,
        user_id: str | None = None,
    ) -> list[dict]:
        self.query_cells_calls.append(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "cell_kind": cell_kind,
                "limit": limit,
                "scope_path": scope_path,
            }
        )
        return self._fact_cells

    async def traverse_cell_graph(self, request):
        from contextunity.core.cell_edges import CellGraphTraversal

        self.traverse_calls.append(request)
        return CellGraphTraversal(nodes=(), edges=(), truncated=False)


def _conversation_record() -> ConversationRecord:
    return ConversationRecord(
        record_id=UUID("11111111-1111-4111-8111-111111111111"),
        tenant_id="acme",
        user_id="user-1",
        role="assistant",
        kind="turn_summary",
        content="hello",
        content_hash="sha256:" + "a" * 64,
        source_hash="sha256:" + "b" * 64,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        metadata_version=1,
        idempotency_key="test:1",
    )


# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture()
def fake_brain():
    return FakeBrainClient()


@pytest.fixture()
def _patch_brain_client(monkeypatch, fake_brain):
    """Replace _get_brain_client with FakeBrainClient."""
    for module in ("executors", "read_search", "read_memory", "read_synapse"):
        monkeypatch.setattr(
            f"contextunity.router.cortex.compiler.platform_tools.brain.{module}._get_brain_client",
            lambda tenant_id, access_token: fake_brain,
        )


def _state_with_token(*, user_id="user-1", tenant_id="acme", **extra):
    """Build a minimal state dict with __token__ (SPOT pattern)."""
    token = ContextToken(
        token_id="t",
        user_id=user_id,
        permissions=("brain:read", "brain:write", "tool:*"),
        allowed_tenants=(tenant_id,),
    )
    return {"__token__": token, "tenant_id": tenant_id, **extra}


# ── Tests: brain_search ──────────────────────────────────────────────────


@pytest.mark.usefixtures("_patch_brain_client")
class TestBrainSearchExecutor:
    @pytest.mark.asyncio
    async def test_extracts_query_from_dynamic_bucket(self, fake_brain):
        state = _state_with_token()
        state["dynamic"] = {"query": "find stuff"}
        result = await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0]["query_text"] == "find stuff"
        assert result["query"] == "find stuff"

    @pytest.mark.asyncio
    async def test_fallback_to_last_message(self, fake_brain):
        state = _state_with_token(
            messages=[{"role": "user", "content": "hello brain"}],
        )
        await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0]["query_text"] == "hello brain"

    @pytest.mark.asyncio
    async def test_empty_state_rejects_query_before_client_io(self, fake_brain):
        state = _state_with_token()
        with pytest.raises(PlatformServiceError, match="non-empty query"):
            await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls == []

    @pytest.mark.asyncio
    async def test_top_k_propagated(self, fake_brain):
        state = _state_with_token(dynamic={"query": "find stuff"})
        await brain_search_executor(state, BrainSearchConfig(top_k=3))
        assert fake_brain.search_calls[0]["limit"] == 3

    @pytest.mark.asyncio
    async def test_collection_filter(self, fake_brain):
        state = _state_with_token(dynamic={"query": "find stuff"})
        await brain_search_executor(state, BrainSearchConfig(collection="docs"))
        assert fake_brain.search_calls[0]["source_types"] == ("docs",)

    @pytest.mark.asyncio
    async def test_tenant_id_from_state(self, fake_brain):
        state = _state_with_token(tenant_id="proj-x", dynamic={"query": "find stuff"})
        await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0]["tenant_id"] == "proj-x"


# ── Tests: brain_memory_read ─────────────────────────────────────────────


@pytest.mark.usefixtures("_patch_brain_client")
class TestBrainMemoryReadExecutor:
    @pytest.mark.asyncio
    async def test_reads_conversation_records_and_facts(self, fake_brain):
        fake_brain._conversation_records = [_conversation_record()]
        fake_brain._fact_cells = [
            {
                "metadata": {"fact_key": "name", "fact_value": "Alice"},
            }
        ]
        state = _state_with_token()
        result = await brain_memory_read_executor(state, BrainMemoryReadConfig())
        assert result["conversation_records"] == [
            conversation_record_to_wire(_conversation_record())
        ]
        assert result["facts"] == {"name": "Alice"}
        assert result["user_id"] == "user-1"

    @pytest.mark.asyncio
    async def test_reads_auto_extract_fact_cells(self, fake_brain):
        fake_brain._fact_cells = [
            {
                "id": "cell-1",
                "cell_kind": "fact",
                "content": "User prefers concise answers",
                "metadata": {
                    "fact_key": "sha256:abc",
                    "fact_value": "User prefers concise answers",
                },
            }
        ]
        state = _state_with_token()
        result = await brain_memory_read_executor(state, BrainMemoryReadConfig())
        assert result["facts"]["sha256:abc"] == "User prefers concise answers"

    @pytest.mark.asyncio
    async def test_facts_limit_propagated(self, fake_brain):
        state = _state_with_token()
        await brain_memory_read_executor(state, BrainMemoryReadConfig(facts_limit=12))
        assert fake_brain.query_cells_calls[0]["limit"] == 12
        assert fake_brain.query_cells_calls[0]["cell_kind"] is None

    @pytest.mark.asyncio
    async def test_rejects_token_without_user_id(self, fake_brain):
        state = _state_with_token(user_id=None)
        with pytest.raises(SecurityError, match="user-bound"):
            await brain_memory_read_executor(state, BrainMemoryReadConfig())

    @pytest.mark.asyncio
    async def test_rejects_cross_user_config_override(self, fake_brain):
        state = _state_with_token(user_id="user-1")
        with pytest.raises(SecurityError, match="must match"):
            await brain_memory_read_executor(state, BrainMemoryReadConfig(user_id="user-2"))

    @pytest.mark.asyncio
    async def test_limit_propagated(self, fake_brain):
        state = _state_with_token()
        await brain_memory_read_executor(state, BrainMemoryReadConfig(last_n=3))
        assert fake_brain.query_conversation_history_calls[0]["limit"] == 3

    @pytest.mark.asyncio
    async def test_scope_path_propagated_to_query_cells(self, fake_brain):
        state = _state_with_token()
        await brain_memory_read_executor(
            state, BrainMemoryReadConfig(scope_path="acme.session", search_depth="standard")
        )
        assert fake_brain.query_cells_calls[0]["scope_path"] == "acme.session"

    @pytest.mark.asyncio
    async def test_identical_read_hits_per_run_cache(self, fake_brain):
        """Phase 3 M04: second identical brain_memory_read in a run is cache-hit."""
        fake_brain._conversation_records = [_conversation_record()]
        fake_brain._fact_cells = [{"metadata": {"fact_key": "name", "fact_value": "Alice"}}]
        state = _state_with_token()
        cfg = BrainMemoryReadConfig(search_depth="standard")
        first = await brain_memory_read_executor(state, cfg)
        # _memory_load uses state_output_key="memory", so the next read sees
        # the previous result (including the embedded per-run cache).
        state["memory"] = first
        second = await brain_memory_read_executor(state, cfg)
        assert first["cache_hit"] is False
        assert second["cache_hit"] is True
        assert second["facts"] == first["facts"]
        assert len(fake_brain.query_conversation_history_calls) == 1
        assert len(fake_brain.query_cells_calls) == 1

    def test_memory_read_cache_key_is_separator_safe(self):
        """Cache keys must not collide when values contain '|' or stringify oddly."""
        import json

        from contextunity.router.cortex.compiler.platform_tools.brain.read_common import (
            memory_read_cache_key,
            structured_cache_key,
        )

        # Pipe-joined keys would collide: scope "acme|session" + memory_scope "default"
        # vs scope "acme" + memory_scope "session|default".
        cfg_a = BrainMemoryReadConfig(scope_path="acme|session", memory_scope="default")
        cfg_b = BrainMemoryReadConfig(scope_path="acme", memory_scope="session|default")
        key_a = memory_read_cache_key("tenant", "user", cfg_a)
        key_b = memory_read_cache_key("tenant", "user", cfg_b)
        assert key_a != key_b

        # Nulls serialize as JSON null, not the string "None".
        assert structured_cache_key(None) == "[null]"
        assert structured_cache_key("None") == '["None"]'
        assert structured_cache_key(None) != structured_cache_key("None")

        # Structured keys are valid JSON arrays.
        parsed = json.loads(key_a)
        assert isinstance(parsed, list)
        assert "acme|session" in parsed


# ── Tests: brain_memory_write ────────────────────────────────────────────


@pytest.mark.usefixtures("_patch_brain_client")
class TestBrainMemoryWriteExecutor:
    @pytest.mark.asyncio
    async def test_writes_conversation_record_from_final_output(self, fake_brain):
        state = _state_with_token(final_output="important discovery")
        result = await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert result["success"] is True
        assert result["conversation_record_id"] == str(
            fake_brain.append_conversation_record_calls[0]["record_id"]
        )
        assert fake_brain.append_conversation_record_calls[0]["content"] == "important discovery"

    @pytest.mark.asyncio
    async def test_writes_conversation_record_from_messages_fallback(self, fake_brain):
        state = _state_with_token(
            messages=[{"role": "assistant", "content": "response text"}],
        )
        await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert "response text" in fake_brain.append_conversation_record_calls[0]["content"]

    @pytest.mark.asyncio
    async def test_rejects_token_without_user_id(self, fake_brain):
        state = _state_with_token(user_id=None)
        with pytest.raises(SecurityError, match="user-bound"):
            await brain_memory_write_executor(state, BrainMemoryWriteConfig())

    @pytest.mark.asyncio
    async def test_rejects_cross_user_config_override(self, fake_brain):
        state = _state_with_token(user_id="user-1")
        with pytest.raises(SecurityError, match="must match"):
            await brain_memory_write_executor(state, BrainMemoryWriteConfig(user_id="user-2"))

    @pytest.mark.asyncio
    async def test_session_id_propagated(self, fake_brain):
        state = _state_with_token(session_id="sess-42")
        await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert fake_brain.append_conversation_record_calls[0]["session_id"] == "sess-42"

    @pytest.mark.asyncio
    async def test_schedules_auto_extract_when_enabled(
        self, fake_brain, monkeypatch: pytest.MonkeyPatch
    ):
        from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

        scheduled: list[str] = []

        def _capture_schedule(*, state, conversation_record_ref) -> None:
            del state
            scheduled.append(str(conversation_record_ref.record_id))

        config = RouterConfig()
        config.memory.auto_extract.enabled = True
        set_core_config(config)
        monkeypatch.setattr(
            "contextunity.router.cortex.memory.auto_extract.maybe_schedule_auto_extract",
            _capture_schedule,
        )
        try:
            state = _state_with_token(
                session_id="sess-42",
                messages=[
                    {"role": "user", "content": "one"},
                    {"role": "assistant", "content": "two"},
                    {"role": "user", "content": "three"},
                ],
            )
            result = await brain_memory_write_executor(state, BrainMemoryWriteConfig())
            expected_id = str(fake_brain.append_conversation_record_calls[0]["record_id"])
            assert result["conversation_record_id"] == expected_id
            assert scheduled == [expected_id]
        finally:
            reset_core_config()


# ── Tests: brain_upsert ─────────────────────────────────────────────────


@pytest.mark.usefixtures("_patch_brain_client")
class TestBrainUpsertExecutor:
    @pytest.mark.asyncio
    async def test_upserts_string_content(self, fake_brain):
        state = _state_with_token(final_output="new document text")
        result = await brain_upsert_executor(state, BrainUpsertConfig())
        assert result["success"] is True
        assert fake_brain.upsert_calls[0]["content"] == "new document text"

    @pytest.mark.asyncio
    async def test_upserts_dict_content_as_string(self, fake_brain):
        state = _state_with_token(final_output={"key": "value"})
        await brain_upsert_executor(state, BrainUpsertConfig())
        assert "key" in fake_brain.upsert_calls[0]["content"]

    @pytest.mark.asyncio
    async def test_public_caller_uses_standalone_manual_cell(self, fake_brain):
        state = _state_with_token(final_output="doc")
        await brain_upsert_executor(state, BrainUpsertConfig(collection="my_collection"))
        assert fake_brain.upsert_calls[0]["source_type"] == "manual"
        assert fake_brain.upsert_calls[0]["cell_kind"] == "document"


# ── Tests: brain_traverse_cell_graph ─────────────────────────────────────


@pytest.mark.usefixtures("_patch_brain_client")
class TestBrainTraverseCellGraphExecutor:
    @pytest.mark.asyncio
    async def test_rejects_oversized_entrypoint_sequence_before_uuid_work_or_client_io(
        self, fake_brain
    ):
        state = _state_with_token(dynamic={"cell_edge_entrypoint_ids": ["not-a-uuid"] * 1001})
        with pytest.raises(PlatformServiceError, match="canonical bound"):
            await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig())
        assert fake_brain.traverse_calls == []

    @pytest.mark.asyncio
    async def test_rejects_non_uuid_entrypoint_before_client_io(self, fake_brain):
        state = _state_with_token(dynamic={"cell_edge_entrypoint_ids": ["not-a-uuid"]})
        with pytest.raises(PlatformServiceError, match="valid UUIDs"):
            await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig())
        assert fake_brain.traverse_calls == []

    @pytest.mark.asyncio
    async def test_entrypoint_and_result_limits_are_independent(self, fake_brain):
        state = _state_with_token(
            dynamic={
                "cell_edge_entrypoint_ids": [
                    "11111111-1111-4111-8111-111111111111",
                    "22222222-2222-4222-8222-222222222222",
                ]
            }
        )
        await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig(limit=1))
        request = fake_brain.traverse_calls[0]
        assert len(request.entrypoint_ids) == 2
        assert request.limit == 1

    @pytest.mark.asyncio
    async def test_calls_canonical_sdk_with_topology_only_request(self, fake_brain):
        state = _state_with_token(
            dynamic={"cell_edge_entrypoint_ids": ["11111111-1111-4111-8111-111111111111"]}
        )
        result = await brain_traverse_cell_graph_executor(
            state,
            BrainTraverseCellGraphConfig(scope_path="acme", max_hops=2, limit=12),
        )
        request = fake_brain.traverse_calls[0]
        assert request.tenant_id == "acme"
        assert request.scope.path == "acme"
        assert request.max_hops == 2
        assert request.limit == 12
        assert result == {"nodes": [], "edges": [], "truncated": False}

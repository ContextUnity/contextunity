"""Behavioral tests for Router executors at the public Brain SDK boundary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

import pytest
from contextunity.core import sdk as brain_sdk
from contextunity.core.cell_edges import CellGraphTraversal, TraverseCellGraphInput
from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEligibilityDecision,
    EngramEvidenceUuidRef,
    EngramGovernanceState,
    EngramKind,
    EngramMaterializationState,
    EngramProvenanceReceipt,
    EngramRecord,
)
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
    CellVisibility,
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload, JsonDict
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from contextunity.router.cortex.compiler.platform_tools.brain.client import BrainClientProtocol
from contextunity.router.cortex.compiler.platform_tools.brain.executors import (
    brain_get_engram_executor,
    brain_memory_read_executor,
    brain_memory_write_executor,
    brain_search_executor,
    brain_traverse_cell_graph_executor,
    brain_upsert_executor,
)
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainGetEngramConfig,
    BrainMemoryReadConfig,
    BrainMemoryWriteConfig,
    BrainSearchConfig,
    BrainTraverseCellGraphConfig,
    BrainUpsertConfig,
)
from contextunity.router.cortex.types import GraphState

from .brain_executor_protocol_support import BrainSdkProtocolDefaults
from .memory.auto_extract_runtime_test_support import RecordingAutoExtractRuntime


@dataclass(frozen=True)
class SearchCall:
    tenant_id: str
    query_text: str
    scope: SearchScope
    source_types: tuple[str, ...]
    limit: int


@dataclass(frozen=True)
class UpsertCall:
    tenant_id: str | None
    cell_kind: CellKind
    content: str
    source_type: str
    metadata: JsonDict | None


@dataclass(frozen=True)
class ConversationAppendCall:
    record_id: UUID
    tenant_id: str
    user_id: str
    content: str
    session_id: str | None


@dataclass(frozen=True)
class ConversationHistoryCall:
    tenant_id: str
    user_id: str | None
    projection: ConversationProjection
    limit: int


@dataclass(frozen=True)
class CellQueryCall:
    tenant_id: str | None
    user_id: str | None
    cell_kind: str | None
    limit: int
    scope_path: str | None


@dataclass(frozen=True)
class BrainClientConstruction:
    tenant_id: str
    token: ContextToken


class BrainSdkBoundaryDouble(BrainSdkProtocolDefaults, BrainClientProtocol):
    """Typed, in-memory double installed through the public ``BrainClient`` SDK."""

    def __init__(self) -> None:
        self.search_calls: list[SearchCall] = []
        self.upsert_calls: list[UpsertCall] = []
        self.append_conversation_record_calls: list[ConversationAppendCall] = []
        self.query_conversation_history_calls: list[ConversationHistoryCall] = []
        self.query_cells_calls: list[CellQueryCall] = []
        self.traverse_calls: list[TraverseCellGraphInput] = []
        self.client_constructions: list[BrainClientConstruction] = []
        self.get_engram_ids: list[str] = []
        self.get_engram_scopes: list[SearchScope] = []
        self.engram_response: EngramRecord | None = None
        self.documents: list[SearchCell] = []
        self.conversation_records: list[ConversationRecord] = []
        self.fact_cells: list[ContextUnitPayload] = []
        self.search_error: ConnectionError | None = None

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        metadata_filter: SearchCellsMetadataFilter | None = None,
        limit: int = 10,
    ) -> SearchCellsResult:
        del metadata_filter
        self.search_calls.append(SearchCall(tenant_id, query_text, scope, source_types, limit))
        if self.search_error is not None:
            raise self.search_error
        return SearchCellsResult(
            cells=tuple(self.documents[:limit]),
            summary=SearchCellsSummary(decision="applied", effective_scope=scope),
        )

    async def upsert_cell(
        self,
        *,
        cell_kind: CellKind,
        content: str,
        tenant_id: str | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        source_type: str = "manual",
        metadata: JsonDict | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: CellVisibility = "tenant",
    ) -> ContextUnitPayload:
        del cell_id, user_id, scope_path, content_hash, source_ref, confidence, visibility
        self.upsert_calls.append(UpsertCall(tenant_id, cell_kind, content, source_type, metadata))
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
        metadata: JsonDict | None = None,
    ) -> ConversationAppendReceipt:
        del role, kind, graph_run_id, idempotency_key, metadata
        self.append_conversation_record_calls.append(
            ConversationAppendCall(record_id, tenant_id, user_id, content, session_id)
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
        del session_id, graph_run_id, older_than_days, offset
        self.query_conversation_history_calls.append(
            ConversationHistoryCall(tenant_id, user_id, projection, limit)
        )
        return self.conversation_records[:limit]

    async def query_cells(
        self,
        *,
        tenant_id: str | None = None,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        user_id: str | None = None,
    ) -> list[ContextUnitPayload]:
        del query_text, source_type, metadata_filter
        self.query_cells_calls.append(
            CellQueryCall(tenant_id, user_id, cell_kind, limit, scope_path)
        )
        return self.fact_cells

    async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> CellGraphTraversal:
        self.traverse_calls.append(request)
        return CellGraphTraversal(nodes=(), edges=(), truncated=False)

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        self.get_engram_ids.append(engram_id)
        self.get_engram_scopes.append(scope)
        return self.engram_response


_PROTOCOL_CHECK: BrainClientProtocol = BrainSdkBoundaryDouble()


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


def _engram_record(*, eligible: bool = True, reason: str = "approved") -> EngramRecord:
    linked_cell_id = UUID("11111111-1111-4111-8111-111111111111")
    evidence_id = UUID("22222222-2222-4222-8222-222222222222")
    content_hash = sha256(b"# Authorized runbook").hexdigest()
    source_hash = "b" * 64
    dependency = EngramDependencyReceipt(
        cell_id=linked_cell_id,
        content_hash="sha256:" + content_hash,
        source_id=evidence_id,
        source_revision_id=UUID("55555555-5555-4555-8555-555555555555"),
        manifest_hash="sha256:" + source_hash,
        scope_path="system",
        visibility="tenant",
        owner_user_id="test-user",
    )
    provenance = EngramProvenanceReceipt(
        source_hash=source_hash,
        dependency_hash=source_hash,
        dependency_ids=(str(linked_cell_id),),
        dependencies=(dependency,),
        scope=SearchScope(mode="exact", path="system"),
        visibility="tenant",
    )
    return EngramRecord(
        engram_id=UUID("33333333-3333-4333-8333-333333333333"),
        revision=1,
        kind=EngramKind("runbook"),
        markdown="# Authorized runbook",
        content_hash=content_hash,
        source_hash=source_hash,
        materialization_state=EngramMaterializationState("active"),
        governance_state=EngramGovernanceState("provisional" if eligible else "blocked"),
        eligibility=EngramEligibilityDecision(
            eligible=eligible, reason=reason, policy_version="test-policy"
        ),
        submitted_confidence=0.8,
        effective_confidence=0.5,
        cap_policy_version="test-cap-policy",
        scope_path="system",
        visibility="tenant",
        cache_key=engram_cache_key(
            content_hash=content_hash,
            source_hash=source_hash,
            scope=provenance.scope,
            visibility="tenant",
            source_visibility="tenant",
            redaction_status="not_redacted",
            source_type="manual",
            reviewer_state="not_required",
        ),
        cache_scope=provenance.scope,
        linked_cell_ids=(linked_cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=evidence_id),),
        provenance=provenance,
    )


# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture()
def fake_brain() -> BrainSdkBoundaryDouble:
    return BrainSdkBoundaryDouble()


@pytest.fixture()
def public_brain_sdk(monkeypatch: pytest.MonkeyPatch, fake_brain: BrainSdkBoundaryDouble) -> None:
    """Compose executors with the public Brain SDK constructor boundary."""

    def build_client(*, tenant_id: str, token: ContextToken) -> BrainSdkBoundaryDouble:
        fake_brain.client_constructions.append(BrainClientConstruction(tenant_id, token))
        return fake_brain

    monkeypatch.setattr(brain_sdk, "BrainClient", build_client)


def _state_with_token(
    *,
    user_id: str | None = "user-1",
    tenant_id: str = "acme",
    dynamic: dict[str, object] | None = None,
    messages: list[BaseMessage] | None = None,
    final_output: dict[str, object] | None = None,
    session_id: str = "",
) -> GraphState:
    """Build a minimal state dict with __token__ (SPOT pattern)."""
    token = ContextToken(
        token_id="t",
        user_id=user_id,
        permissions=("brain:read", "brain:write", "tool:*"),
        allowed_tenants=(tenant_id,),
    )
    return {
        "messages": messages or [],
        "metadata": {},
        "tenant_id": tenant_id,
        "session_id": session_id,
        "platform": "test",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "__token__": token,
        "final_output": final_output or {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": dynamic or {},
    }


# ── Tests: brain_get_engram ──────────────────────────────────────────────


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainGetEngramExecutor:
    @pytest.mark.asyncio
    async def test_returns_eligible_record_with_verified_tenant_and_token(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = _state_with_token(tenant_id="proj-x")
        config = BrainGetEngramConfig(
            engram_id=UUID("44444444-4444-4444-8444-444444444444"),
            scope=SearchScope(mode="exact", path="system"),
        )
        fake_brain.engram_response = _engram_record()

        result = await brain_get_engram_executor(state, config)

        assert result == fake_brain.engram_response.model_dump(mode="json")
        assert fake_brain.get_engram_ids == [str(config.engram_id)]
        token = state.get("__token__")
        assert isinstance(token, ContextToken)
        assert fake_brain.client_constructions == [BrainClientConstruction("proj-x", token)]
        assert fake_brain.get_engram_scopes == [SearchScope(mode="exact", path="system")]

    @pytest.mark.asyncio
    async def test_rejects_missing_engram_with_default_tenant_scope(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        result = await brain_get_engram_executor(
            _state_with_token(),
            BrainGetEngramConfig(engram_id=UUID("44444444-4444-4444-8444-111111111111")),
        )

        assert result == {"eligible": False, "reason": "not_authorized_or_not_found"}
        assert fake_brain.get_engram_scopes == [SearchScope(mode="tenant")]

    @pytest.mark.asyncio
    async def test_rejects_ineligible_engram_with_bounded_owner_reason(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        reason = "x" * 600
        fake_brain.engram_response = _engram_record(eligible=False, reason=reason)

        result = await brain_get_engram_executor(
            _state_with_token(),
            BrainGetEngramConfig(
                engram_id=UUID("44444444-4444-4444-8444-444444444444"),
                scope=SearchScope(mode="exact", path="system"),
            ),
        )

        assert result == {"eligible": False, "reason": reason[:512]}


# ── Tests: brain_search ──────────────────────────────────────────────────


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainSearchExecutor:
    @pytest.mark.asyncio
    async def test_extracts_query_from_dynamic_bucket(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token()
        state["dynamic"] = {"query": "find stuff"}
        result = await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0].query_text == "find stuff"
        assert result["query"] == "find stuff"

    @pytest.mark.asyncio
    async def test_fallback_to_last_message(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(
            messages=[HumanMessage(content="hello brain")],
        )
        await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0].query_text == "hello brain"

    @pytest.mark.asyncio
    async def test_empty_state_rejects_query_before_client_io(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        state = _state_with_token()
        with pytest.raises(PlatformServiceError, match="non-empty query"):
            await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls == []

    @pytest.mark.asyncio
    async def test_top_k_propagated(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(dynamic={"query": "find stuff"})
        await brain_search_executor(state, BrainSearchConfig(top_k=3))
        assert fake_brain.search_calls[0].limit == 3

    @pytest.mark.asyncio
    async def test_collection_filter(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(dynamic={"query": "find stuff"})
        await brain_search_executor(state, BrainSearchConfig(collection="docs"))
        assert fake_brain.search_calls[0].source_types == ("docs",)

    @pytest.mark.asyncio
    async def test_tenant_id_from_state(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(tenant_id="proj-x", dynamic={"query": "find stuff"})
        await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0].tenant_id == "proj-x"

    @pytest.mark.asyncio
    async def test_projects_public_sdk_outage(self, fake_brain: BrainSdkBoundaryDouble):
        fake_brain.search_error = ConnectionError("brain unavailable")
        state = _state_with_token(dynamic={"query": "find stuff"})
        with pytest.raises(ConnectionError, match="brain unavailable"):
            await brain_search_executor(state, BrainSearchConfig())
        assert fake_brain.search_calls[0].tenant_id == "acme"


# ── Tests: brain_memory_read ─────────────────────────────────────────────


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainMemoryReadExecutor:
    @pytest.mark.asyncio
    async def test_reads_conversation_records_and_facts(self, fake_brain: BrainSdkBoundaryDouble):
        fake_brain.conversation_records = [_conversation_record()]
        fake_brain.fact_cells = [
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
    async def test_reads_auto_extract_fact_cells(self, fake_brain: BrainSdkBoundaryDouble):
        fake_brain.fact_cells = [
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
        assert result["facts"] == {"sha256:abc": "User prefers concise answers"}

    @pytest.mark.asyncio
    async def test_facts_limit_propagated(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token()
        await brain_memory_read_executor(state, BrainMemoryReadConfig(facts_limit=12))
        assert fake_brain.query_cells_calls[0].limit == 12
        assert fake_brain.query_cells_calls[0].cell_kind is None

    @pytest.mark.asyncio
    async def test_rejects_token_without_user_id(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(user_id=None)
        with pytest.raises(SecurityError, match="user-bound"):
            await brain_memory_read_executor(state, BrainMemoryReadConfig())

    @pytest.mark.asyncio
    async def test_rejects_cross_user_config_override(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(user_id="user-1")
        with pytest.raises(SecurityError, match="must match"):
            await brain_memory_read_executor(state, BrainMemoryReadConfig(user_id="user-2"))

    @pytest.mark.asyncio
    async def test_limit_propagated(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token()
        await brain_memory_read_executor(state, BrainMemoryReadConfig(last_n=3))
        assert fake_brain.query_conversation_history_calls[0].limit == 3

    @pytest.mark.asyncio
    async def test_scope_path_propagated_to_query_cells(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token()
        await brain_memory_read_executor(
            state, BrainMemoryReadConfig(scope_path="acme.session", search_depth="standard")
        )
        assert fake_brain.query_cells_calls[0].scope_path == "acme.session"

    @pytest.mark.asyncio
    async def test_identical_read_hits_per_run_cache(self, fake_brain: BrainSdkBoundaryDouble):
        """Phase 3 M04: second identical brain_memory_read in a run is cache-hit."""
        fake_brain.conversation_records = [_conversation_record()]
        fake_brain.fact_cells = [{"metadata": {"fact_key": "name", "fact_value": "Alice"}}]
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


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainMemoryWriteExecutor:
    @pytest.mark.asyncio
    async def test_writes_conversation_record_from_final_output(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        state = _state_with_token(final_output={"content": "important discovery"})
        result = await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert result["success"] is True
        assert result["conversation_record_id"] == str(
            fake_brain.append_conversation_record_calls[0].record_id
        )
        assert "important discovery" in fake_brain.append_conversation_record_calls[0].content

    @pytest.mark.asyncio
    async def test_writes_conversation_record_from_messages_fallback(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        state = _state_with_token(
            messages=[AIMessage(content="response text")],
        )
        await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert "response text" in fake_brain.append_conversation_record_calls[0].content

    @pytest.mark.asyncio
    async def test_rejects_token_without_user_id(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(user_id=None)
        with pytest.raises(SecurityError, match="user-bound"):
            await brain_memory_write_executor(state, BrainMemoryWriteConfig())

    @pytest.mark.asyncio
    async def test_rejects_cross_user_config_override(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(user_id="user-1")
        with pytest.raises(SecurityError, match="must match"):
            await brain_memory_write_executor(state, BrainMemoryWriteConfig(user_id="user-2"))

    @pytest.mark.asyncio
    async def test_session_id_propagated(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(session_id="sess-42")
        await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert fake_brain.append_conversation_record_calls[0].session_id == "sess-42"

    @pytest.mark.asyncio
    async def test_composes_auto_extract_runtime_ports_after_memory_write(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

        config = RouterConfig()
        config.local_mode = True
        config.memory.auto_extract.enabled = True
        config.memory.auto_extract.graph_completion.enabled = True
        config.memory.auto_extract.min_messages = 3
        set_core_config(config)
        try:
            runtime = RecordingAutoExtractRuntime()

            state = _state_with_token(
                tenant_id="acme_backend",
                session_id="sess-42",
                messages=[
                    HumanMessage(content="one"),
                    AIMessage(content="two"),
                    HumanMessage(content="three"),
                ],
            )
            result = await brain_memory_write_executor(
                state, BrainMemoryWriteConfig(), auto_extract_ports=runtime.ports()
            )
            expected_id = str(fake_brain.append_conversation_record_calls[0].record_id)
            assert result["conversation_record_id"] == expected_id
            await runtime.drain()

            assert len(runtime.run_jobs) == 1
            assert runtime.run_jobs[0].conversation_record_id == expected_id
            assert [event_type for event_type, _ in runtime.terminal_events] == [
                "router.memory.auto_extract.scheduled"
            ]
        finally:
            reset_core_config()


# ── Tests: brain_upsert ─────────────────────────────────────────────────


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainUpsertExecutor:
    @pytest.mark.asyncio
    async def test_upserts_string_content(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(final_output={"content": "new document text"})
        result = await brain_upsert_executor(state, BrainUpsertConfig())
        assert result["success"] is True
        assert "new document text" in fake_brain.upsert_calls[0].content

    @pytest.mark.asyncio
    async def test_upserts_dict_content_as_string(self, fake_brain: BrainSdkBoundaryDouble):
        state = _state_with_token(final_output={"key": "value"})
        await brain_upsert_executor(state, BrainUpsertConfig())
        assert "key" in fake_brain.upsert_calls[0].content

    @pytest.mark.asyncio
    async def test_public_caller_uses_standalone_manual_cell(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        state = _state_with_token(final_output={"content": "doc"})
        await brain_upsert_executor(state, BrainUpsertConfig(collection="my_collection"))
        assert fake_brain.upsert_calls[0].source_type == "manual"
        assert fake_brain.upsert_calls[0].cell_kind == "document"


# ── Tests: brain_traverse_cell_graph ─────────────────────────────────────


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainTraverseCellGraphExecutor:
    @pytest.mark.asyncio
    async def test_rejects_oversized_entrypoint_sequence_before_uuid_work_or_client_io(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        state = _state_with_token(dynamic={"cell_edge_entrypoint_ids": ["not-a-uuid"] * 1001})
        with pytest.raises(PlatformServiceError, match="canonical bound"):
            await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig())
        assert fake_brain.traverse_calls == []

    @pytest.mark.asyncio
    async def test_rejects_non_uuid_entrypoint_before_client_io(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
        state = _state_with_token(dynamic={"cell_edge_entrypoint_ids": ["not-a-uuid"]})
        with pytest.raises(PlatformServiceError, match="valid UUIDs"):
            await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig())
        assert fake_brain.traverse_calls == []

    @pytest.mark.asyncio
    async def test_entrypoint_and_result_limits_are_independent(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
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
    async def test_calls_canonical_sdk_with_topology_only_request(
        self, fake_brain: BrainSdkBoundaryDouble
    ):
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


pytestmark = pytest.mark.ordinary

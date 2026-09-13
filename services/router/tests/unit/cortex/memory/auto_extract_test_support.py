from __future__ import annotations

from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.cell_edges import CellGraphTraversal, TraverseCellGraphInput
from contextunity.core.engrams import EngramRecord
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    ConversationRecord,
    ConversationRecordRef,
    conversation_source_hash,
)
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.search_cells import SearchCellsResult, SearchScope
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from contextunity.core.udb import DebugCase, DebugCaseQuery, FaultOccurrence, RecoveryEvidence
from langchain_core.messages import HumanMessage

from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.compiler.platform_tools.brain.client import BrainClientProtocol
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ConversationMessage,
    ExtractedCellCandidate,
    ResolvedAutoExtractPolicy,
    compute_content_hash,
    compute_conversation_hash,
)
from contextunity.router.cortex.memory.auto_extract_coordination import (
    AtomicCoordinationStore as AtomicCoordinationStoreProtocol,
)
from contextunity.router.cortex.types import GraphState
from contextunity.router.cortex.types.project import ExecutionMetadata
from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

from ..brain_executor_protocol_support import BrainSdkProtocolDefaults

_MODEL_ID = "provider/extractor"

__all__ = [
    "_conversation_ref",
    "_fixture_extractor",
    "_job_from_conversation",
    "_load_phase3_fixtures",
    "_model_response",
    "_policy_from_config",
    "_state_with_token",
    "RecordingBrainClient",
    "AtomicCoordinationStore",
    "auto_extract_state",
    "conversation_ref",
    "drain_scheduler_tasks",
    "fixture_extractor",
    "fixture_job",
    "policy_from_config",
]


def _model_response(*, text: str) -> ModelResponse:
    """Build a response whose provider metadata derives from one model id."""
    provider, separator, model_name = _MODEL_ID.partition("/")
    assert separator
    return ModelResponse(
        text=text,
        raw_provider=ProviderInfo(
            provider=provider,
            model_name=model_name,
            model_key=_MODEL_ID,
        ),
    )


class RecordingBrainClient(BrainSdkProtocolDefaults, BrainClientProtocol):
    def __init__(
        self,
        *,
        fail_upsert: bool = False,
        fail_enqueue: bool = False,
        fail_append: bool = False,
    ) -> None:
        self.fail_upsert = fail_upsert
        self.fail_enqueue = fail_enqueue
        self.fail_append = fail_append
        self.upserts: list[dict[str, object]] = []
        self.synapses_recorded: list[dict[str, object]] = []
        self.synapse_rows: list[SynapseRecord] = []
        self.query_synapses_calls: list[dict[str, object]] = []
        self.enqueues: list[dict[str, object]] = []

    async def upsert_cell(self, **kwargs: object) -> ContextUnitPayload:
        if self.fail_upsert:
            raise ConnectionError("brain unavailable")
        payload = dict(kwargs)
        self.upserts.append(payload)
        content_hash = payload.get("content_hash")
        return {
            "id": f"cell-{len(self.upserts)}",
            "content_hash": content_hash,
            "tenant_id": payload.get("tenant_id"),
        }

    async def search_cells(self, **kwargs: object) -> SearchCellsResult:
        del kwargs
        raise AssertionError("search_cells is outside the auto-extract test seam")

    async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> CellGraphTraversal:
        del request
        raise AssertionError("traverse_cell_graph is outside the auto-extract test seam")

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        del occurrence
        raise AssertionError("fault reporting is outside the auto-extract test seam")

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        del evidence
        raise AssertionError("recovery reporting is outside the auto-extract test seam")

    async def query_debug_cases(self, query: DebugCaseQuery) -> list[DebugCase]:
        del query
        return []

    async def query_recurring_faults(self, query: DebugCaseQuery) -> list[DebugCase]:
        del query
        return []

    async def append_conversation_record(self, **kwargs: object) -> ConversationAppendReceipt:
        del kwargs
        if self.fail_append:
            raise ConnectionError("conversation append unavailable")
        raise AssertionError("conversation persistence is outside the auto-extract test seam")

    async def query_conversation_history(self, **kwargs: object) -> list[ConversationRecord]:
        del kwargs
        return []

    async def query_cells(self, **kwargs: object) -> list[ContextUnitPayload]:
        del kwargs
        return []

    async def get_cell(self, **kwargs: object) -> ContextUnitPayload | None:
        del kwargs
        return None

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        del engram_id, scope
        raise AssertionError("Engram reads are outside the auto-extract test seam")

    async def write_blackboard(self, **kwargs: object) -> ContextUnitPayload:
        del kwargs
        raise AssertionError("blackboard writes are outside the auto-extract test seam")

    async def read_blackboard(self, **kwargs: object) -> ContextUnitPayload:
        del kwargs
        raise AssertionError("blackboard reads are outside the auto-extract test seam")

    async def query_synapses(self, **kwargs: object) -> list[SynapseRecord]:
        self.query_synapses_calls.append(dict(kwargs))
        return list(self.synapse_rows)

    async def enqueue_cell_embedding(self, **kwargs: object) -> ContextUnitPayload:
        """Record the production enqueue boundary without generating a vector."""
        payload = dict(kwargs)
        self.enqueues.append(payload)
        if self.fail_enqueue:
            raise ConnectionError("embedding queue unavailable")
        return {"status": "pending", "accepted": True, "job_id": "job-1"}

    async def record_synapse(self, **kwargs: object) -> ContextUnitPayload:
        payload = dict(kwargs)
        self.synapses_recorded.append(payload)
        return {"id": f"syn-{len(self.synapses_recorded)}"}

    async def update_synapse_q(self, **kwargs: object) -> ContextUnitPayload:
        del kwargs
        raise AssertionError("synapse updates are outside the auto-extract test seam")


class AtomicCoordinationStore(AtomicCoordinationStoreProtocol):
    """Deterministic Redis protocol harness for public coordinator contract tests."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def set_if_absent(self, key: str, value: str, *, ttl_seconds: int) -> bool:
        del ttl_seconds
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def get_required(self, key: str) -> str | None:
        return self.values.get(key)

    async def compare_and_delete(self, key: str, expected: str) -> bool:
        if self.values.get(key) != expected:
            return False
        del self.values[key]
        return True

    async def compare_and_set(
        self,
        key: str,
        expected: str,
        value: str,
        *,
        ttl_seconds: int | None,
    ) -> bool:
        del ttl_seconds
        if self.values.get(key) != expected:
            return False
        self.values[key] = value
        return True


async def _fixture_extractor(
    messages: list[ConversationMessage], *, model_id: str
) -> list[ExtractedCellCandidate]:
    """Deterministic test seam; production always calls the model registry."""
    del model_id
    return [
        ExtractedCellCandidate(
            cell_kind="fact",
            content=message.content.strip(),
            confidence=0.7,
            content_hash=compute_content_hash(
                tenant_id="acme_backend",
                user_id="user-1",
                cell_kind="fact",
                content=message.content,
            ),
        )
        for message in messages
        if message.role in {"user", "human"}
        and any(marker in message.content.lower() for marker in {"fact", "prefer"})
    ]


def _policy_from_config(config: RouterConfig) -> ResolvedAutoExtractPolicy:
    cfg = config.memory.auto_extract
    return ResolvedAutoExtractPolicy(
        enabled=cfg.enabled,
        graph_completion_enabled=cfg.graph_completion.enabled if cfg.enabled else False,
        graph_completion_hash_dedup=cfg.graph_completion.hash_dedup,
        user_message_enabled=cfg.user_message.enabled if cfg.enabled else False,
        user_message_cooldown_seconds=cfg.user_message.cooldown_seconds,
        min_messages=cfg.min_messages,
        max_facts_per_extraction=cfg.max_facts_per_extraction,
        max_cost_usd=cfg.max_cost_usd,
        confidence_threshold=cfg.confidence_threshold,
        extraction_model=cfg.extraction_model,
        coordination_lease_seconds=cfg.coordination_lease_seconds,
    )


FIXTURE_DIR = Path(__file__).resolve().parents[6] / "tests" / "fixtures" / "phase3"


def _load_phase3_fixtures() -> JsonDict:
    convs = json_loads((FIXTURE_DIR / "conversations_seed_43.json").read_text())
    if not is_json_dict(convs):
        raise ValueError("invalid conversations fixture")
    return {"conversations": convs}


def _state_with_token(access_token: ContextToken, **fields: object) -> dict[str, object]:
    """Build graph state with authoritative ``__token__`` (not client-writable tenant_id)."""
    return {"__token__": access_token, **fields}


def _conversation_ref(
    identity: str,
    *,
    tenant_id: str = "acme_backend",
    graph_run_id: str | None = None,
) -> ConversationRecordRef:
    """Build deterministic strict provenance for Router auto-extract tests."""
    try:
        record_id = UUID(identity)
    except ValueError:
        record_id = uuid5(NAMESPACE_URL, f"test:conversation:{tenant_id}:{identity}")
    parsed_run_id = UUID(graph_run_id) if graph_run_id else None
    return ConversationRecordRef(
        record_id=record_id,
        tenant_id=tenant_id,
        source_hash=conversation_source_hash(f"test:{tenant_id}:{identity}"),
        graph_run_id=parsed_run_id,
        idempotency_key=f"test:{identity}",
    )


def conversation_ref(
    identity: str,
    *,
    tenant_id: str = "acme_backend",
    graph_run_id: str | None = None,
) -> ConversationRecordRef:
    """Build strict provenance through the shared auto-extract fixture seam."""
    return _conversation_ref(identity, tenant_id=tenant_id, graph_run_id=graph_run_id)


def auto_extract_state(
    access_token: ContextToken,
    messages: list[ConversationMessage],
    *,
    session_id: str = "session-1",
    metadata: ExecutionMetadata | None = None,
) -> GraphState:
    """Build the public scheduler's complete graph-state input."""
    if any(message.role not in {"user", "human"} for message in messages):
        raise ValueError("scheduler test state accepts user messages only")
    return {
        "messages": [HumanMessage(content=message.content) for message in messages],
        "metadata": metadata or {},
        "tenant_id": "acme_backend",
        "session_id": session_id,
        "platform": "test",
        "access_token": access_token,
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
        "__token__": access_token,
    }


async def drain_scheduler_tasks() -> None:
    """Wait for all production-scheduled extraction tasks to finish."""
    from contextunity.router.cortex.memory.auto_extract import drain_auto_extract_background_tasks

    await drain_auto_extract_background_tasks()


def _job_from_conversation(conv: JsonDict) -> AutoExtractJob | None:
    messages_raw = conv.get("messages")
    if not isinstance(messages_raw, list):
        return None
    messages = [
        ConversationMessage(role=str(m["role"]), content=str(m["content"]))
        for m in messages_raw
        if isinstance(m, dict) and "role" in m and "content" in m
    ]
    if not messages:
        return None
    tenant_id = str(conv.get("tenant_id") or "acme_backend")
    conversation_record_ref = _conversation_ref(
        str(conv.get("id") or "conversation_record-1"),
        tenant_id=tenant_id,
        graph_run_id=str(conv.get("graph_run_id") or "") or None,
    )
    return AutoExtractJob(
        tenant_id=tenant_id,
        user_id="user-1",
        session_id="session-1",
        graph_run_id=conversation_record_ref.graph_run_id,
        conversation_record_ref=conversation_record_ref,
        messages=messages,
        conversation_hash=compute_conversation_hash(messages),
    )


def fixture_job(fixtures: JsonDict) -> AutoExtractJob:
    """Return the canonical acme fixture job or fail the test setup clearly."""
    conversations = fixtures.get("conversations")
    if not is_json_dict(conversations):
        raise ValueError("phase3 conversations fixture is not an object")
    tenant_conversations = conversations.get("acme_backend")
    if not isinstance(tenant_conversations, list) or not tenant_conversations:
        raise ValueError("phase3 acme fixture has no conversations")
    conversation = tenant_conversations[0]
    if not is_json_dict(conversation):
        raise ValueError("phase3 conversation fixture is not an object")
    job = _job_from_conversation(conversation)
    if job is None:
        raise ValueError("phase3 conversation fixture does not create an auto-extract job")
    return job


async def fixture_extractor(
    messages: list[ConversationMessage], *, model_id: str
) -> list[ExtractedCellCandidate]:
    """Expose the deterministic candidate extractor to owner tests."""
    return await _fixture_extractor(messages, model_id=model_id)


def policy_from_config(config: RouterConfig) -> ResolvedAutoExtractPolicy:
    """Expose policy construction through the shared owner fixture seam."""
    return _policy_from_config(config)

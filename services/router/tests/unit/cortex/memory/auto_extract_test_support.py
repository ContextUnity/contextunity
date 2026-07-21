from __future__ import annotations

from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.parsing import json_loads
from contextunity.core.sdk.conversation import (
    ConversationRecordRef,
    conversation_source_hash,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ConversationMessage,
    ExtractedCellCandidate,
    ResolvedAutoExtractPolicy,
    compute_content_hash,
    compute_conversation_hash,
)
from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

_MODEL_ID = "provider/extractor"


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


class RecordingBrainClient:
    def __init__(self, *, fail_upsert: bool = False, fail_enqueue: bool = False) -> None:
        self.fail_upsert = fail_upsert
        self.fail_enqueue = fail_enqueue
        self.upserts: list[JsonDict] = []
        self.synapses_recorded: list[JsonDict] = []
        self.synapse_rows: list[JsonDict] = []
        self.query_synapses_calls: list[JsonDict] = []
        self.enqueues: list[JsonDict] = []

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

    async def query_synapses(self, **kwargs: object) -> list[JsonDict]:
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


async def asyncio_sleep_zero() -> None:
    import asyncio

    await asyncio.sleep(0)

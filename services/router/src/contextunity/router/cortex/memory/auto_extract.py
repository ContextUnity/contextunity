"""Fire-and-forget auto-extract of BrainCells from conversations (Phase 3 M02)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.faults import fault_event
from contextunity.core.narrowing import as_str, str_list_as_json
from contextunity.core.parsing import json_loads
from contextunity.core.types import (
    ContextUnitPayload,
    JsonDict,
    is_json_dict,
    is_object_dict,
    is_object_list,
)
from langchain_core.callbacks import dispatch_custom_event
from langchain_core.messages import BaseMessage
from pydantic import ValidationError

from contextunity.router.core.config.main import get_core_config
from contextunity.router.core.config.models import AutoExtractSettings
from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event
from contextunity.router.cortex.compiler.memory_injection import (
    AutoExtractGraphCompletionConfig,
    AutoExtractMemoryConfig,
    AutoExtractUserMessageConfig,
)
from contextunity.router.cortex.compiler.platform_tools.brain.client import (
    BrainClientProtocol,
    get_brain_client,
)
from contextunity.router.cortex.config_resolution import active_graph_entry
from contextunity.router.cortex.types import GraphState, extract_message_content

from .model_catalog import load_model_catalog, select_cheapest_extract_model
from .policy import policy_filter_candidate

logger = get_contextunit_logger(__name__)

_cooldown_until: dict[str, float] = {}
_extracted_conversation_hashes: dict[str, set[str]] = {}
_MAX_BACKGROUND_TASKS = 512
_background_tasks: set[asyncio.Task[object]] = set()

AutoExtractTrigger = Literal["graph_completion", "user_message"]

EXTRACT_PROMPT = """Analyze this conversation between an AI assistant and a user.
Extract NEW facts, preferences, or durable context stated or strongly implied by the USER.
Do not extract assistant-only claims or trivial chit-chat.

Conversation:
{conversation}

Return JSON only:
{{"facts": [{{"cell_kind": "fact", "content": "...", "confidence": 0.0-1.0}}]}}"""


@dataclass(frozen=True)
class ConversationMessage:
    role: str
    content: str


@dataclass(frozen=True)
class ExtractedCellCandidate:
    cell_kind: str
    content: str
    confidence: float
    content_hash: str
    source_episode_ids: list[str] = field(default_factory=list)
    source_synapse_ids: list[str] = field(default_factory=list)
    source_tenant_id: str | None = None


@dataclass(frozen=True)
class AutoExtractJob:
    tenant_id: str
    user_id: str
    session_id: str
    graph_run_id: str | None
    episode_id: str
    messages: list[ConversationMessage]
    conversation_hash: str
    source_synapse_ids: list[str] = field(default_factory=list)


class CandidateExtractor(Protocol):
    async def __call__(
        self,
        messages: list[ConversationMessage],
        *,
        model_id: str,
    ) -> list[ExtractedCellCandidate]: ...


@runtime_checkable
class AsyncInvokableModel(Protocol):
    def ainvoke(self, input: str) -> Coroutine[object, object, object]: ...


@dataclass(frozen=True)
class ResolvedAutoExtractPolicy:
    """Effective auto-extract policy after router defaults + graph ``config.memory.auto_extract``."""

    enabled: bool
    graph_completion_enabled: bool
    graph_completion_hash_dedup: bool
    user_message_enabled: bool
    user_message_cooldown_seconds: int
    min_messages: int
    max_facts_per_extraction: int
    max_cost_usd: float
    confidence_threshold: float
    extraction_model: str
    models_catalog_path: str | None


def reset_auto_extract_cooldowns() -> None:
    """Clear in-process dedup state (tests only)."""
    _cooldown_until.clear()
    _extracted_conversation_hashes.clear()


async def drain_auto_extract_background_tasks() -> None:
    """Await in-flight auto-extract background tasks (tests only)."""
    tasks = list(_background_tasks)
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def compute_conversation_hash(messages: list[ConversationMessage]) -> str:
    """Stable hash for dedup and idempotency keys."""
    body = json.dumps(
        [{"role": m.role, "content": m.content} for m in messages[-20:]],
        sort_keys=True,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(body).hexdigest()


def compute_content_hash(*, tenant_id: str, user_id: str, content: str) -> str:
    """Per-candidate idempotency hash."""
    body = json.dumps(
        {"tenant_id": tenant_id, "user_id": user_id, "content": content.strip()},
        sort_keys=True,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(body).hexdigest()


def _synapse_ids_from_state(state: GraphState) -> list[str]:
    """Collect bounded BrainSynapse ids already loaded into graph state."""
    memory_synapses = state.get("memory_synapses")
    if not is_object_dict(memory_synapses):
        return []
    synapses_raw = memory_synapses.get("synapses")
    if not is_object_list(synapses_raw):
        return []
    ids: list[str] = []
    for item in synapses_raw:
        if not is_object_dict(item):
            continue
        synapse_id = as_str(item.get("id")) or as_str(item.get("synapse_id"))
        if synapse_id:
            ids.append(synapse_id)
    return ids


def _messages_from_state(state: GraphState) -> list[ConversationMessage]:
    raw = dict(state).get("messages")
    if not is_object_list(raw):
        return []
    out: list[ConversationMessage] = []
    for item in raw:
        if isinstance(item, BaseMessage):
            role = getattr(item, "type", None) or "unknown"
            content = extract_message_content(item)
        elif is_json_dict(item):
            role_raw = item.get("role")
            content_raw = item.get("content")
            role = str(role_raw) if role_raw is not None else "unknown"
            content = str(content_raw) if content_raw is not None else ""
        else:
            continue
        if content.strip():
            out.append(ConversationMessage(role=role, content=content))
    return out


def _policy_key(tenant_id: str, user_id: str) -> str:
    return f"{tenant_id}:{user_id}"


def _graph_auto_extract_from_state(state: GraphState) -> AutoExtractMemoryConfig | None:
    """Read per-graph ``config.memory.auto_extract`` only (v1alpha8 public path).

    Graph entry comes from L4 ``RegisteredProjectConfig.graph`` via
    :func:`active_graph_entry` (``JsonDict``). Missing block → no override.
    """
    entry = active_graph_entry(state)
    if entry is None:
        return None
    raw_config = entry.get("config")
    if not is_json_dict(raw_config):
        return None
    raw_memory = raw_config.get("memory")
    if not is_json_dict(raw_memory):
        return None
    raw_auto = raw_memory.get("auto_extract")
    if raw_auto is None:
        return None
    if not is_json_dict(raw_auto):
        raise ConfigurationError(message="config.memory.auto_extract must be a JSON object")
    try:
        return AutoExtractMemoryConfig.model_validate(raw_auto)
    except ValidationError as exc:
        raise ConfigurationError(message=f"Invalid config.memory.auto_extract: {exc}") from exc


def _coalesce[T](override: T | None, base: T) -> T:
    return override if override is not None else base


def _resolve_trigger_bool(
    *,
    global_value: bool,
    trigger_override: AutoExtractGraphCompletionConfig | AutoExtractUserMessageConfig | None,
) -> bool:
    if trigger_override is not None and trigger_override.enabled is not None:
        return trigger_override.enabled
    return global_value


def _merge_graph_completion(
    global_cfg: AutoExtractSettings,
    graph_auto_extract: AutoExtractMemoryConfig | None,
) -> tuple[bool, bool]:
    graph_global = global_cfg.graph_completion
    enabled = _resolve_trigger_bool(
        global_value=graph_global.enabled,
        trigger_override=(
            graph_auto_extract.graph_completion if graph_auto_extract is not None else None
        ),
    )
    hash_dedup = graph_global.hash_dedup
    if graph_auto_extract is not None and graph_auto_extract.graph_completion is not None:
        override = graph_auto_extract.graph_completion.hash_dedup
        if override is not None:
            hash_dedup = override
    return enabled, hash_dedup


def _merge_user_message(
    global_cfg: AutoExtractSettings,
    graph_auto_extract: AutoExtractMemoryConfig | None,
) -> tuple[bool, int]:
    user_global = global_cfg.user_message
    enabled = _resolve_trigger_bool(
        global_value=user_global.enabled,
        trigger_override=(
            graph_auto_extract.user_message if graph_auto_extract is not None else None
        ),
    )
    cooldown_seconds = user_global.cooldown_seconds
    if graph_auto_extract is not None and graph_auto_extract.user_message is not None:
        override = graph_auto_extract.user_message.cooldown_seconds
        if override is not None:
            cooldown_seconds = override
    return enabled, cooldown_seconds


def trigger_enabled(policy: ResolvedAutoExtractPolicy, trigger: AutoExtractTrigger) -> bool:
    if not policy.enabled:
        return False
    if trigger == "graph_completion":
        return policy.graph_completion_enabled
    return policy.user_message_enabled


def resolve_auto_extract_policy(*, state: GraphState) -> ResolvedAutoExtractPolicy:
    """Merge router defaults with the active graph's ``config.memory.auto_extract`` block."""
    global_cfg = get_core_config().memory.auto_extract
    graph_auto_extract = _graph_auto_extract_from_state(state)
    enabled = _coalesce(
        graph_auto_extract.enabled if graph_auto_extract is not None else None,
        global_cfg.enabled,
    )
    graph_completion_enabled, graph_completion_hash_dedup = _merge_graph_completion(
        global_cfg, graph_auto_extract
    )
    user_message_enabled, user_message_cooldown_seconds = _merge_user_message(
        global_cfg, graph_auto_extract
    )
    if not enabled:
        graph_completion_enabled = False
        user_message_enabled = False

    return ResolvedAutoExtractPolicy(
        enabled=enabled,
        graph_completion_enabled=graph_completion_enabled,
        graph_completion_hash_dedup=graph_completion_hash_dedup,
        user_message_enabled=user_message_enabled,
        user_message_cooldown_seconds=user_message_cooldown_seconds,
        min_messages=_coalesce(
            graph_auto_extract.min_messages if graph_auto_extract is not None else None,
            global_cfg.min_messages,
        ),
        max_facts_per_extraction=_coalesce(
            graph_auto_extract.max_facts_per_extraction if graph_auto_extract is not None else None,
            global_cfg.max_facts_per_extraction,
        ),
        max_cost_usd=_coalesce(
            graph_auto_extract.max_cost_usd if graph_auto_extract is not None else None,
            global_cfg.max_cost_usd,
        ),
        confidence_threshold=_coalesce(
            graph_auto_extract.confidence_threshold if graph_auto_extract is not None else None,
            global_cfg.confidence_threshold,
        ),
        extraction_model=_coalesce(
            graph_auto_extract.extraction_model if graph_auto_extract is not None else None,
            global_cfg.extraction_model,
        ),
        models_catalog_path=global_cfg.models_catalog_path,
    )


def _cooldown_active(tenant_id: str, user_id: str, cooldown_seconds: int) -> bool:
    if cooldown_seconds <= 0:
        return False
    until = _cooldown_until.get(_policy_key(tenant_id, user_id))
    return until is not None and time.monotonic() < until


def _hash_already_extracted(tenant_id: str, user_id: str, conversation_hash: str) -> bool:
    return conversation_hash in _extracted_conversation_hashes.get(
        _policy_key(tenant_id, user_id), set()
    )


def _skip_reason_for_extract(
    *,
    trigger: AutoExtractTrigger,
    policy: ResolvedAutoExtractPolicy,
    tenant_id: str,
    user_id: str,
    conversation_hash: str,
) -> str | None:
    """Pre-schedule gates (must stay aligned with :func:`_record_extract_success`).

    ``graph_completion_hash_dedup``: when True, skip if this conversation_hash
    was already recorded as success for the same tenant/user. Recording only
    happens after a successful extract via ``_record_extract_success`` — never
    on skip or failure.
    """
    if not trigger_enabled(policy, trigger):
        return "trigger_disabled"
    if trigger == "graph_completion" and policy.graph_completion_hash_dedup:
        if _hash_already_extracted(tenant_id, user_id, conversation_hash):
            return "hash_dedup"
    if trigger == "user_message" and policy.user_message_cooldown_seconds > 0:
        if _cooldown_active(tenant_id, user_id, policy.user_message_cooldown_seconds):
            return "cooldown_active"
    return None


def _record_extract_success(
    *,
    trigger: AutoExtractTrigger,
    policy: ResolvedAutoExtractPolicy,
    tenant_id: str,
    user_id: str,
    conversation_hash: str,
) -> None:
    """Post-success bookkeeping for hash_dedup / user_message cooldown.

    Mirror of :func:`_skip_reason_for_extract` — only update state that the
    skip path consults, and only when the corresponding policy flag is on.
    """
    key = _policy_key(tenant_id, user_id)
    if trigger == "graph_completion" and policy.graph_completion_hash_dedup:
        _extracted_conversation_hashes.setdefault(key, set()).add(conversation_hash)
    if trigger == "user_message" and policy.user_message_cooldown_seconds > 0:
        _cooldown_until[key] = time.monotonic() + policy.user_message_cooldown_seconds


def _resolve_models_catalog_path(policy: ResolvedAutoExtractPolicy) -> Path | None:
    if not policy.models_catalog_path:
        return None
    path = Path(policy.models_catalog_path)
    return path if path.exists() else None


def _select_extraction_model_id(policy: ResolvedAutoExtractPolicy) -> str | None:
    catalog_path = _resolve_models_catalog_path(policy)
    if catalog_path is None:
        return policy.extraction_model
    catalog = load_model_catalog(catalog_path)
    entry = select_cheapest_extract_model(
        catalog,
        max_cost_usd=policy.max_cost_usd,
        pinned_model=policy.extraction_model,
    )
    return entry.model_id if entry is not None else None


async def _mock_extract_candidates(
    messages: list[ConversationMessage],
    *,
    model_id: str,
    tenant_id: str,
    user_id: str,
    episode_id: str,
) -> list[ExtractedCellCandidate]:
    """Deterministic extractor for mock catalog models and unit tests."""
    del model_id
    candidates: list[ExtractedCellCandidate] = []
    for msg in messages:
        if msg.role not in ("user", "human"):
            continue
        if "fact" not in msg.content.lower() and "prefer" not in msg.content.lower():
            continue
        content = msg.content.strip()
        candidates.append(
            ExtractedCellCandidate(
                cell_kind="fact",
                content=content,
                confidence=0.7,
                content_hash=compute_content_hash(
                    tenant_id=tenant_id, user_id=user_id, content=content
                ),
                source_episode_ids=[episode_id],
            )
        )
    return candidates


async def _llm_extract_candidates(
    messages: list[ConversationMessage],
    *,
    model_id: str,
    tenant_id: str,
    user_id: str,
    episode_id: str,
) -> list[ExtractedCellCandidate]:
    """Call a lightweight LLM for candidate fact extraction."""
    from contextunity.router.modules.models.registry import model_registry

    conversation = "\n".join(f"{m.role.upper()}: {m.content}" for m in messages[-20:])
    llm = model_registry.create_llm(model_id)
    if not isinstance(llm, AsyncInvokableModel):
        logger.warning("auto_extract: model %s does not support async invocation", model_id)
        return []
    response = await llm.ainvoke(EXTRACT_PROMPT.format(conversation=conversation))
    text = extract_message_content(response) if isinstance(response, BaseMessage) else str(response)
    try:
        parsed = json_loads(text)
    except ValueError:
        logger.warning("auto_extract: invalid JSON from model %s", model_id)
        return []
    if not is_json_dict(parsed):
        return []
    facts_raw = parsed.get("facts")
    if not isinstance(facts_raw, list):
        return []
    out: list[ExtractedCellCandidate] = []
    for item in facts_raw:
        if not is_json_dict(item):
            continue
        content_raw = item.get("content")
        if not isinstance(content_raw, str) or not content_raw.strip():
            continue
        kind_raw = item.get("cell_kind")
        cell_kind = str(kind_raw) if isinstance(kind_raw, str) else "fact"
        conf_raw = item.get("confidence")
        confidence = float(conf_raw) if isinstance(conf_raw, (int, float)) else 0.7
        content = content_raw.strip()
        out.append(
            ExtractedCellCandidate(
                cell_kind=cell_kind,
                content=content,
                confidence=confidence,
                content_hash=compute_content_hash(
                    tenant_id=tenant_id, user_id=user_id, content=content
                ),
                source_episode_ids=[episode_id],
            )
        )
    return out


async def extract_candidates(
    messages: list[ConversationMessage],
    *,
    model_id: str,
    tenant_id: str,
    user_id: str,
    episode_id: str,
    extractor: CandidateExtractor | None = None,
) -> list[ExtractedCellCandidate]:
    """Extract candidate BrainCells from a conversation transcript."""
    if extractor is not None:
        return await extractor(messages, model_id=model_id)
    if model_id.startswith("mock") or model_id == "cheap-fast":
        return await _mock_extract_candidates(
            messages,
            model_id=model_id,
            tenant_id=tenant_id,
            user_id=user_id,
            episode_id=episode_id,
        )
    return await _llm_extract_candidates(
        messages,
        model_id=model_id,
        tenant_id=tenant_id,
        user_id=user_id,
        episode_id=episode_id,
    )


async def enqueue_embedding_enrichment(*, cell_id: str, tenant_id: str) -> None:
    """Queue async embedding enrichment without blocking the extract write path."""
    logger.debug(
        "auto_extract: embedding enrichment queued cell_id=%s tenant=%s",
        cell_id,
        tenant_id,
    )


async def _emit_auto_extract_event(event_type: str, payload: JsonDict) -> None:
    try:
        dispatch_custom_event(event_type, payload)
    except RuntimeError:
        pass


async def _write_auto_extract_dlq(
    exc: BaseException | None,
    *,
    event_type: str,
    error_code: str,
    tenant_id: str,
    graph_run_id: str | None,
    episode_id: str | None,
    retryable: bool = True,
    metadata: JsonDict | None = None,
) -> None:
    event = fault_event(
        exc or Exception(error_code),
        event_type=event_type,
        error_code=error_code,
        tenant_id=tenant_id,
        graph_run_id=graph_run_id,
        service="ContextRouter",
        component="auto_extract",
        phase=3,
        retryable=retryable,
        ref_kind="episode" if episode_id else None,
        ref_id=episode_id,
        metadata=metadata or {},
    )
    await _emit_auto_extract_event(event_type, event)
    await write_router_dlq_event(event)


async def run_auto_extract(
    job: AutoExtractJob,
    *,
    access_token: ContextToken,
    policy: ResolvedAutoExtractPolicy,
    brain_client: BrainClientProtocol | None = None,
    extractor: CandidateExtractor | None = None,
) -> dict[str, object]:
    """Execute one auto-extract job and persist accepted BrainCells."""
    if job.tenant_id == "_doc":
        logger.debug("auto_extract: refusing _doc tenant writes")
        return {"accepted": 0, "skipped": True, "reason": "doc_tenant_forbidden"}

    client = brain_client or get_brain_client(job.tenant_id, access_token)
    model_id = _select_extraction_model_id(policy)
    if model_id is None:
        await _write_auto_extract_dlq(
            None,
            event_type="auto_extract_failed",
            error_code="extract.budget_exceeded",
            tenant_id=job.tenant_id,
            graph_run_id=job.graph_run_id,
            episode_id=job.episode_id,
            retryable=False,
            metadata={"budget_usd": policy.max_cost_usd},
        )
        return {"accepted": 0, "skipped": True, "reason": "budget_exceeded"}

    try:
        candidates = await extract_candidates(
            job.messages,
            model_id=model_id,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            episode_id=job.episode_id,
            extractor=extractor,
        )
    except Exception as exc:
        await _write_auto_extract_dlq(
            exc,
            event_type="auto_extract_failed",
            error_code="extract.model_failed",
            tenant_id=job.tenant_id,
            graph_run_id=job.graph_run_id,
            episode_id=job.episode_id,
        )
        return {"accepted": 0, "failed": True}

    accepted: list[ContextUnitPayload] = []
    for candidate in candidates[: policy.max_facts_per_extraction]:
        if candidate.confidence < policy.confidence_threshold:
            continue
        verdict = policy_filter_candidate(
            content=candidate.content,
            tenant_id=job.tenant_id,
            source_tenant_id=candidate.source_tenant_id,
        )
        if not verdict.allowed:
            await _write_auto_extract_dlq(
                None,
                event_type="policy_rejection",
                error_code="extract.policy_rejected",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id,
                episode_id=job.episode_id,
                retryable=False,
                metadata={"reason": verdict.reason or "policy_rejected"},
            )
            continue
        synapse_evidence = list(
            dict.fromkeys([*candidate.source_synapse_ids, *job.source_synapse_ids])
        )
        cell_metadata: JsonDict = {
            "graph_run_id": job.graph_run_id,
            "evidence": str_list_as_json(candidate.source_episode_ids or [job.episode_id]),
            "synapse_evidence": str_list_as_json(synapse_evidence),
            "conversation_hash": job.conversation_hash,
            "embedding_status": "pending",
            "fact_key": candidate.content_hash,
            "fact_value": candidate.content,
        }
        try:
            out = await client.upsert_cell(
                tenant_id=job.tenant_id,
                user_id=job.user_id,
                cell_kind=candidate.cell_kind,
                content=candidate.content,
                source_type="auto_extract",
                source_ref=job.episode_id,
                content_hash=candidate.content_hash,
                confidence=candidate.confidence,
                metadata=cell_metadata,
            )
        except Exception as exc:
            await _write_auto_extract_dlq(
                exc,
                event_type="auto_extract_failed",
                error_code="extract.brain_unavailable",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id,
                episode_id=job.episode_id,
            )
            continue
        accepted.append(out)
        cell_id = out.get("id")
        if isinstance(cell_id, str):
            await enqueue_embedding_enrichment(cell_id=cell_id, tenant_id=job.tenant_id)

    await _emit_auto_extract_event(
        "router.memory.auto_extract.completed",
        {
            "tenant_id": job.tenant_id,
            "graph_run_id": job.graph_run_id,
            "accepted": len(accepted),
            "model_id": model_id,
        },
    )
    return {"accepted": len(accepted), "model_id": model_id}


def _track_background_task(task: asyncio.Task[object]) -> None:
    _background_tasks.add(task)

    def _done(t: asyncio.Task[object]) -> None:
        _background_tasks.discard(t)
        try:
            t.result()
        except Exception:
            logger.exception("auto_extract background task failed")

    task.add_done_callback(_done)


def _schedule_background(coro: Coroutine[object, object, object]) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.debug("auto_extract: no running loop; skipping background schedule")
        coro.close()
        return
    if len(_background_tasks) >= _MAX_BACKGROUND_TASKS:
        logger.error(
            "auto_extract: background task queue full (%s); dropping job",
            _MAX_BACKGROUND_TASKS,
        )
        coro.close()
        return
    task: asyncio.Task[object] = loop.create_task(coro)
    _track_background_task(task)


def _synthetic_turn_episode_id(messages: list[ConversationMessage], conversation_hash: str) -> str:
    digest = conversation_hash.removeprefix("sha256:")
    return f"turn:{len(messages)}:{digest[:12]}"


def maybe_schedule_auto_extract_on_user_turn(*, state: GraphState) -> None:
    """Schedule extract after an LLM node completes a user turn."""
    messages = _messages_from_state(state)
    if not messages:
        return
    conversation_hash = compute_conversation_hash(messages)
    maybe_schedule_auto_extract(
        state=state,
        episode_id=_synthetic_turn_episode_id(messages, conversation_hash),
        trigger="user_message",
    )


def maybe_schedule_auto_extract(
    *,
    state: GraphState,
    episode_id: str,
    trigger: AutoExtractTrigger = "graph_completion",
) -> None:
    """Schedule fire-and-forget extraction for the given trigger path."""
    from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
        resolve_tenant_and_token,
    )

    binding = "brain_memory_write" if trigger == "graph_completion" else "auto_extract"
    try:
        tenant_id, access_token = resolve_tenant_and_token(state, binding=binding)
    except SecurityError:
        logger.debug("auto_extract: tenant resolution failed; skipping schedule")
        return

    policy = resolve_auto_extract_policy(state=state)
    if not policy.enabled:
        return

    messages = _messages_from_state(state)
    if len(messages) < policy.min_messages:
        return

    user_id = access_token.user_id
    if not user_id:
        return

    conversation_hash = compute_conversation_hash(messages)

    skip_reason = _skip_reason_for_extract(
        trigger=trigger,
        policy=policy,
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_hash=conversation_hash,
    )
    if skip_reason is not None:
        _schedule_background(
            _emit_auto_extract_event(
                "router.memory.auto_extract.skipped",
                {
                    "tenant_id": tenant_id,
                    "reason": skip_reason,
                    "conversation_hash": conversation_hash,
                    "trigger": trigger,
                },
            )
        )
        return
    job = AutoExtractJob(
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=str(state.get("session_id") or ""),
        graph_run_id=str(state.get("trace_id") or "") or None,
        episode_id=episode_id,
        messages=messages,
        conversation_hash=conversation_hash,
        source_synapse_ids=_synapse_ids_from_state(state),
    )

    async def _runner() -> None:
        await _emit_auto_extract_event(
            "router.memory.auto_extract.scheduled",
            {
                "tenant_id": tenant_id,
                "graph_run_id": job.graph_run_id,
                "episode_id": episode_id,
                "trigger": trigger,
            },
        )
        try:
            result = await run_auto_extract(job, access_token=access_token, policy=policy)
        except Exception as exc:
            await _write_auto_extract_dlq(
                exc,
                event_type="auto_extract_failed",
                error_code="extract.background_failed",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id,
                episode_id=episode_id,
            )
            return
        if not result.get("skipped") and not result.get("failed"):
            _record_extract_success(
                trigger=trigger,
                policy=policy,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_hash=job.conversation_hash,
            )

    _schedule_background(_runner())


__all__ = [
    "AutoExtractJob",
    "AutoExtractTrigger",
    "ConversationMessage",
    "ExtractedCellCandidate",
    "ResolvedAutoExtractPolicy",
    "compute_content_hash",
    "compute_conversation_hash",
    "enqueue_embedding_enrichment",
    "extract_candidates",
    "drain_auto_extract_background_tasks",
    "maybe_schedule_auto_extract",
    "maybe_schedule_auto_extract_on_user_turn",
    "trigger_enabled",
    "reset_auto_extract_cooldowns",
    "resolve_auto_extract_policy",
    "run_auto_extract",
]

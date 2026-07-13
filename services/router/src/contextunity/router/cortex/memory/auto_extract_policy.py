"""Policy resolution and scheduling-state gates for auto-extraction."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_str
from contextunity.core.types import is_json_dict, is_object_dict, is_object_list
from langchain_core.messages import BaseMessage
from pydantic import ValidationError

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.compiler.memory_injection import (
    AutoExtractGraphCompletionConfig,
    AutoExtractMemoryConfig,
    AutoExtractUserMessageConfig,
)
from contextunity.router.cortex.config_resolution import active_graph_entry
from contextunity.router.cortex.types import GraphState, extract_message_content

from .auto_extract_contracts import AutoExtractTrigger, ConversationMessage


@dataclass(frozen=True)
class ResolvedAutoExtractPolicy:
    """Effective policy after router defaults and active graph overrides."""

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
    coordination_lease_seconds: int


def synapse_ids_from_state(state: GraphState) -> list[str]:
    """Collect bounded synapse evidence already loaded in graph state."""
    memory_synapses = state.get("memory_synapses")
    if not is_object_dict(memory_synapses):
        return []
    raw_synapses = memory_synapses.get("synapses")
    if not is_object_list(raw_synapses):
        return []
    return [
        synapse_id
        for item in raw_synapses
        if is_object_dict(item)
        and (synapse_id := as_str(item.get("id")) or as_str(item.get("synapse_id")))
    ]


def messages_from_state(state: GraphState) -> list[ConversationMessage]:
    """Normalize graph messages into content-bearing conversation messages."""
    raw_messages = state.get("messages")
    if not is_object_list(raw_messages):
        return []
    messages: list[ConversationMessage] = []
    for item in raw_messages:
        if isinstance(item, BaseMessage):
            role = getattr(item, "type", None) or "unknown"
            content = extract_message_content(item)
        elif is_json_dict(item):
            role = str(item.get("role") or "unknown")
            content = str(item.get("content") or "")
        else:
            continue
        if content.strip():
            messages.append(ConversationMessage(role=role, content=content))
    return messages


def _graph_auto_extract_from_state(state: GraphState) -> AutoExtractMemoryConfig | None:
    entry = active_graph_entry(state)
    if entry is None:
        return None
    config = entry.get("config")
    if not is_json_dict(config):
        return None
    memory = config.get("memory")
    if not is_json_dict(memory):
        return None
    raw = memory.get("auto_extract")
    if raw is None:
        return None
    if not is_json_dict(raw):
        raise ConfigurationError(message="config.memory.auto_extract must be a JSON object")
    try:
        return AutoExtractMemoryConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigurationError(message=f"Invalid config.memory.auto_extract: {exc}") from exc


def _coalesce[T](override: T | None, base: T) -> T:
    return override if override is not None else base


def _trigger_enabled(
    global_value: bool,
    override: AutoExtractGraphCompletionConfig | AutoExtractUserMessageConfig | None,
) -> bool:
    return (
        override.enabled if override is not None and override.enabled is not None else global_value
    )


def resolve_auto_extract_policy(*, state: GraphState) -> ResolvedAutoExtractPolicy:
    """Resolve operator defaults with the active graph memory policy."""
    global_cfg = get_core_config().memory.auto_extract
    graph_cfg = _graph_auto_extract_from_state(state)
    completion_override = graph_cfg.graph_completion if graph_cfg is not None else None
    user_override = graph_cfg.user_message if graph_cfg is not None else None
    enabled = _coalesce(graph_cfg.enabled if graph_cfg is not None else None, global_cfg.enabled)
    completion_enabled = _trigger_enabled(global_cfg.graph_completion.enabled, completion_override)
    user_enabled = _trigger_enabled(global_cfg.user_message.enabled, user_override)
    if not enabled:
        completion_enabled = False
        user_enabled = False
    configured_extraction_model = _coalesce(
        graph_cfg.extraction_model if graph_cfg is not None else None,
        global_cfg.extraction_model,
    ).strip()
    extraction_model = configured_extraction_model or get_core_config().models.default_llm
    return ResolvedAutoExtractPolicy(
        enabled=enabled,
        graph_completion_enabled=completion_enabled,
        graph_completion_hash_dedup=_coalesce(
            completion_override.hash_dedup if completion_override is not None else None,
            global_cfg.graph_completion.hash_dedup,
        ),
        user_message_enabled=user_enabled,
        user_message_cooldown_seconds=_coalesce(
            user_override.cooldown_seconds if user_override is not None else None,
            global_cfg.user_message.cooldown_seconds,
        ),
        min_messages=_coalesce(
            graph_cfg.min_messages if graph_cfg is not None else None, global_cfg.min_messages
        ),
        max_facts_per_extraction=_coalesce(
            graph_cfg.max_facts_per_extraction if graph_cfg is not None else None,
            global_cfg.max_facts_per_extraction,
        ),
        max_cost_usd=_coalesce(
            graph_cfg.max_cost_usd if graph_cfg is not None else None, global_cfg.max_cost_usd
        ),
        confidence_threshold=_coalesce(
            graph_cfg.confidence_threshold if graph_cfg is not None else None,
            global_cfg.confidence_threshold,
        ),
        extraction_model=extraction_model,
        coordination_lease_seconds=global_cfg.coordination_lease_seconds,
    )


def trigger_enabled(policy: ResolvedAutoExtractPolicy, trigger: AutoExtractTrigger) -> bool:
    """Check whether one configured trigger is active."""
    return policy.enabled and (
        policy.graph_completion_enabled
        if trigger == "graph_completion"
        else policy.user_message_enabled
    )


def skip_reason_for_extract(
    *, trigger: AutoExtractTrigger, policy: ResolvedAutoExtractPolicy
) -> str | None:
    """Return a config-only pre-schedule rejection reason, if any."""
    if not trigger_enabled(policy, trigger):
        return "trigger_disabled"
    return None


__all__ = [
    "ResolvedAutoExtractPolicy",
    "messages_from_state",
    "resolve_auto_extract_policy",
    "skip_reason_for_extract",
    "synapse_ids_from_state",
    "trigger_enabled",
]

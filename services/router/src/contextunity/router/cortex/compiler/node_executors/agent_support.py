"""Pure message and manifest helpers for compiled agent-node execution."""

from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.helpers import parse_tool_ref as _parse_tool_ref
from contextunity.core.types import is_object_dict, is_object_list
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from ...compiler.types import CompilerNodeSpec, ProjectManifest
from ...types import GraphState

DEFAULT_AGENT_GOAL = (
    "Help the user accomplish their task using the approved tools available to this agent. "
    "Prefer concrete, verifiable progress and clearly report blockers."
)


def tool_calls_from_message(message: object) -> list[object]:
    """Return tool call payloads from a LangChain-style assistant message."""
    raw = getattr(message, "tool_calls", None)
    return list(raw) if is_object_list(raw) else []


def _message_from_item(item: object) -> BaseMessage:
    """Coerce an arbitrary graph-state item into a LangChain message."""
    if isinstance(item, BaseMessage):
        return item
    if is_object_dict(item):
        role = str(item.get("role", "user"))
        content = str(item.get("content", ""))
        if role == "system":
            return SystemMessage(content=content)
        return HumanMessage(content=content)
    return HumanMessage(content=str(item))


def messages_from_state(state: GraphState, input_key: str) -> list[BaseMessage]:
    """Extract and normalize graph-state messages for chat-model invocation."""
    raw_messages = state.get(input_key, [])
    if is_object_list(raw_messages):
        return [_message_from_item(item) for item in raw_messages]
    if raw_messages:
        return [_message_from_item(raw_messages)]
    return [HumanMessage(content="")]


def resolve_allowed_tool_names(
    node_spec: CompilerNodeSpec, graph_config: ProjectManifest
) -> list[str]:
    """Build the deduplicated manifest allowlist for an agent node."""
    resolved_raw = graph_config.get("federated_tool_map", {})
    resolved_federated: dict[str, str] = {}
    if is_object_dict(resolved_raw):
        for key, value in resolved_raw.items():
            if isinstance(value, str):
                resolved_federated[str(key)] = value

    names: list[str] = []
    for ref in node_spec.get("tools") or []:
        kind, name = _parse_tool_ref(ref)
        if kind == "federated":
            name = resolved_federated.get(name, name)
        if name and name not in names:
            names.append(name)

    if node_spec.get("toolkits"):
        raise ConfigurationError(
            "Agent node toolkits must be expanded to explicit tools by the SDK bundle generator"
        )

    return names


def resolve_goal_prompt(
    node_spec: CompilerNodeSpec,
    node_config: dict[str, object],
    manifest_config: ProjectManifest,
) -> str:
    """Resolve the first non-empty agent goal through its declared cascade."""
    inner_config = manifest_config.get("config", manifest_config)
    candidates = (
        node_spec.get("goal"),
        node_config.get("goal"),
        manifest_config.get("goal"),
        inner_config.get("goal"),
    )
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return DEFAULT_AGENT_GOAL


__all__ = [
    "DEFAULT_AGENT_GOAL",
    "messages_from_state",
    "resolve_allowed_tool_names",
    "resolve_goal_prompt",
    "tool_calls_from_message",
]

"""LLM Node Executor for the Graph Compiler.
Creates a LangGraph node function that invokes a typed model-registry port
for real LLM calls. Reads/writes from state keys specified in manifest config.
Persona resolution (node > global > default):
    1. node_spec["persona"] — explicit per-node persona template name
    2. manifest_config["persona"] — project-wide default
    3. DEFAULT_PERSONA ("contextunity-harmless-agent")
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from contextunity.core import get_contextunit_logger
from contextunity.core.types import is_object_dict
from langchain_core.callbacks import dispatch_custom_event

from ...compiler.types import CompilerNodeSpec
from ...events import BrainEvent, BrainEventPayload, BrainEventType
from ...types import StateUpdate
from .llm_factory import make_llm_node

if TYPE_CHECKING:
    from contextunity.router.core import RouterConfig
    from contextunity.router.modules.models.base import BaseLLM

logger = get_contextunit_logger(__name__)


class LLMNodeRegistryPort(Protocol):
    """Public provider-creation boundary for one compiled LLM node."""

    def create_llm(
        self,
        key: str,
        *,
        config: RouterConfig | None = None,
        **kwargs: object,
    ) -> BaseLLM:
        """Return the configured provider for an explicit model key."""
        ...


class LLMNodeEventPort(Protocol):
    """Public observability boundary for compiled LLM node outcomes."""

    def emit_brain_event(
        self,
        event_type: BrainEventType,
        node_name: str,
        data: BrainEventPayload,
    ) -> None:
        """Emit a typed Brain event without exposing callback internals."""

    def emit_model_selection_event(self, event_name: str, data: Mapping[str, object]) -> None:
        """Emit a conductor selection event; may raise ``RuntimeError``."""

    def record_model_selection_dispatch_failure(self) -> None:
        """Record the documented conductor-event delivery alarm."""


@dataclass(frozen=True)
class LLMNodeRuntimePorts:
    """Typed external collaborators captured by a compiled LLM node."""

    registry: LLMNodeRegistryPort
    events: LLMNodeEventPort


class _DefaultLLMNodeEventPort:
    """Production callback and alarm adapter for compiled LLM nodes."""

    def emit_brain_event(
        self,
        event_type: BrainEventType,
        node_name: str,
        data: BrainEventPayload,
    ) -> None:
        try:
            dispatch_custom_event(
                "brain_event",
                {"event": BrainEvent(type=event_type, node=node_name, data=data)},
            )
        except RuntimeError:
            pass

    def emit_model_selection_event(self, event_name: str, data: Mapping[str, object]) -> None:
        dispatch_custom_event(event_name, data)

    def record_model_selection_dispatch_failure(self) -> None:
        from contextunity.router.conductor import record_conductor_runtime_alarm

        record_conductor_runtime_alarm("model_selection_event_dispatch_failed")


def default_llm_node_runtime_ports() -> LLMNodeRuntimePorts:
    """Build the production ports at the graph-compilation injection boundary."""
    from contextunity.router.modules.models.registry.main import model_registry

    return LLMNodeRuntimePorts(registry=model_registry, events=_DefaultLLMNodeEventPort())


def _with_conductor_dynamic(
    update: StateUpdate, conductor: dict[str, object] | None
) -> StateUpdate:
    if conductor is None:
        return update
    dynamic_raw = update.get("dynamic")
    dynamic = dict(dynamic_raw) if is_object_dict(dynamic_raw) else {}
    dynamic["conductor"] = conductor
    return {**update, "dynamic": dynamic}


def _string_object_dict(value: object) -> dict[str, object]:
    """Return a string-keyed object dict when possible."""
    if not is_object_dict(value):
        return {}
    return {str(key): item for key, item in value.items()}


def _estimate_prompt_tokens(text: object) -> int:
    """Rough token estimate from character length (≈4 chars/token)."""
    if text is None:
        return 0
    raw = text if isinstance(text, str) else str(text)
    if not raw:
        return 0
    return max(1, (len(raw) + 3) // 4)


def _optional_positive_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if num > 0 else None
    return None


def _task_type_for_llm_node(
    node_spec: CompilerNodeSpec,
    config_task_type: str | None,
) -> str:
    """Resolve conductor task_type: explicit pin, else role-based, else llm_prompt."""
    for candidate in (node_spec.get("task_type"), config_task_type):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    role_raw = node_spec.get("node_role") or "worker"
    role = str(role_raw).strip().lower() if role_raw is not None else "worker"
    if role in {"planner", "plan"}:
        return "plan"
    if role in {"router", "route"}:
        return "route"
    if role in {"tool", "tools"}:
        return "tool_call"
    return "llm_prompt"


def _system_for_model_request(system_prompt: str | None) -> str | None:
    """Sanitize a system prompt for ``ModelRequest.system``.

    Strips whitespace and converts empty / whitespace-only strings
    to ``None`` — providers reject blank system prompts.

    Args:
        system_prompt: Raw prompt text or ``None``.

    Returns:
        Stripped non-empty string, or ``None``.
    """
    if system_prompt is None:
        return None
    stripped = system_prompt.strip()
    return stripped or None


def with_conductor_dynamic(update: StateUpdate, conductor: dict[str, object] | None) -> StateUpdate:
    """Expose the preserved helper across the split module boundary."""
    return _with_conductor_dynamic(update, conductor)


def string_object_dict(value: object) -> dict[str, object]:
    """Expose the preserved helper across the split module boundary."""
    return _string_object_dict(value)


def estimate_prompt_tokens(text: object) -> int:
    """Expose the preserved helper across the split module boundary."""
    return _estimate_prompt_tokens(text)


def optional_positive_float(value: object) -> float | None:
    """Expose the preserved helper across the split module boundary."""
    return _optional_positive_float(value)


def task_type_for_llm_node(
    node_spec: CompilerNodeSpec,
    config_task_type: str | None,
) -> str:
    """Expose the preserved helper across the split module boundary."""
    return _task_type_for_llm_node(node_spec, config_task_type)


def system_for_model_request(system_prompt: str | None) -> str | None:
    """Expose the preserved helper across the split module boundary."""
    return _system_for_model_request(system_prompt)


__all__ = [
    "LLMNodeEventPort",
    "LLMNodeRegistryPort",
    "LLMNodeRuntimePorts",
    "default_llm_node_runtime_ports",
    "make_llm_node",
]

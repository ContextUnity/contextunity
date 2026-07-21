"""LLM Node Executor for the Graph Compiler.
Creates a LangGraph node function that invokes model_registry.create_llm()
for real LLM calls. Reads/writes from state keys specified in manifest config.
Persona resolution (node > global > default):
    1. node_spec["persona"] — explicit per-node persona template name
    2. manifest_config["persona"] — project-wide default
    3. DEFAULT_PERSONA ("contextunity-harmless-agent")
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.types import is_object_dict
from langchain_core.callbacks import dispatch_custom_event

from ...compiler.types import CompilerNodeSpec
from ...events import BrainEvent, BrainEventPayload, BrainEventType
from ...types import StateUpdate
from .llm_factory import make_llm_node

logger = get_contextunit_logger(__name__)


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


def _emit_brain_event(event_type: BrainEventType, node_name: str, data: BrainEventPayload) -> None:
    """Dispatch a ``BrainEvent`` via LangChain custom event callback.

    Silently swallows ``RuntimeError`` when no callback manager is
    active (e.g., during unit tests or standalone execution).

    Args:
        event_type: Semantic event tag (``llm_error``, ``llm_start``, etc.).
        node_name: Logical node identifier for trace grouping.
        data: Event payload dict matching ``BrainEventPayload``.
    """
    try:
        dispatch_custom_event(
            "brain_event",
            {"event": BrainEvent(type=event_type, node=node_name, data=data)},
        )
    except RuntimeError:
        pass


def _get_model_registry():
    """Lazy import to avoid circular dependencies at module level."""
    from contextunity.router.modules.models.registry.main import model_registry

    return model_registry


def get_model_registry():
    """Return the registry through the legacy monkeypatch seam."""
    return _get_model_registry()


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


def emit_brain_event(event_type: BrainEventType, node_name: str, data: BrainEventPayload) -> None:
    """Expose the preserved helper across the split module boundary."""
    _emit_brain_event(event_type, node_name, data)


__all__ = ["make_llm_node"]

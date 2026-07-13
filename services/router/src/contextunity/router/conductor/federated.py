"""Graph-scoped federated binding context for model-selection metadata."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core.narrowing import as_str
from contextunity.core.types import JsonDict, is_json_dict

from .types import FederatedBindingContext

# Written by federated node executor; read by conductor callers (LLM / extract).
STATE_FEDERATED_BINDING_KEY = "_conductor_federated_binding"

# tool_result keys allowed in events / state (no free-form user content).
_TOOL_RESULT_SAFE_KEYS: frozenset[str] = frozenset(
    {
        "status",
        "duration_ms",
        "error_code",
        "retryable",
        "http_status",
        "code",
    }
)
_MAX_SAFE_STRING_LEN = 64


def sanitize_tool_result_for_events(raw: object) -> JsonDict:
    """Keep only non-content telemetry fields from a federated tool_result.

    Strips free-form / user-controlled payloads so observability events do not
    ship PII or tenant data from federated tools.
    """
    if not is_json_dict(raw):
        return {}
    out: JsonDict = {}
    for key in _TOOL_RESULT_SAFE_KEYS:
        if key not in raw:
            continue
        value = raw[key]
        if key == "duration_ms" or key == "http_status":
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                out[key] = int(value)
            continue
        if key == "retryable":
            if isinstance(value, bool):
                out[key] = value
            continue
        if isinstance(value, str):
            stripped = value.strip()
            if stripped:
                out[key] = stripped[:_MAX_SAFE_STRING_LEN]
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            # allow numeric error codes
            out[key] = value
    return out


def federated_binding_from_mapping(raw: object) -> FederatedBindingContext | None:
    """Parse a state/dict federated binding payload."""
    if not is_json_dict(raw):
        return None
    binding = as_str(raw.get("binding")).strip()
    if not binding.startswith("federated:"):
        return None
    graph_id = as_str(raw.get("graph_id")).strip() or "unknown"
    node_id = as_str(raw.get("node_id")).strip() or "unknown"
    tool_result = sanitize_tool_result_for_events(raw.get("tool_result"))
    graph_scoped = raw.get("graph_scoped")
    return FederatedBindingContext(
        binding=binding,
        graph_id=graph_id,
        node_id=node_id,
        graph_scoped=bool(graph_scoped) if graph_scoped is not None else True,
        tool_result=tool_result,
    )


def federated_binding_from_state(state: Mapping[str, object]) -> FederatedBindingContext | None:
    """Read last federated binding stamped on graph state (does not rank models).

    Accepts any ``Mapping`` view of graph state — do **not** shallow-copy the
    full state at call sites; pass the state mapping directly.
    """
    direct = federated_binding_from_mapping(state.get(STATE_FEDERATED_BINDING_KEY))
    dynamic_ctx: FederatedBindingContext | None = None
    dynamic = state.get("dynamic")
    if is_json_dict(dynamic):
        dynamic_ctx = federated_binding_from_mapping(dynamic.get("federated_binding"))
    if direct is not None:
        if dynamic_ctx is not None and dynamic_ctx != direct:
            from .runtime import record_conductor_runtime_alarm

            record_conductor_runtime_alarm("federated_binding_conflict")
        return direct
    if dynamic_ctx is not None:
        return dynamic_ctx
    return None


def federated_binding_state_update(
    *,
    binding: str,
    graph_id: str,
    node_id: str,
    tool_result: JsonDict | None = None,
    graph_scoped: bool = True,
) -> JsonDict:
    """State patch to record a federated tool path for later model selection metadata."""
    safe_result = sanitize_tool_result_for_events(tool_result or {})
    payload: JsonDict = {
        "binding": binding if binding.startswith("federated:") else f"federated:{binding}",
        "graph_id": graph_id,
        "node_id": node_id,
        "graph_scoped": graph_scoped,
        "tool_result": safe_result,
    }
    return {STATE_FEDERATED_BINDING_KEY: payload}


__all__ = [
    "STATE_FEDERATED_BINDING_KEY",
    "federated_binding_from_mapping",
    "federated_binding_from_state",
    "federated_binding_state_update",
    "sanitize_tool_result_for_events",
]

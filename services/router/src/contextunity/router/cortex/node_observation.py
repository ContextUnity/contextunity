"""Typed post-node execution observations for BrainSynapse evidence."""

from __future__ import annotations

import re
from hashlib import sha256
from time import perf_counter
from typing import Literal, TypedDict, TypeGuard

from contextunity.core import ContextToken
from contextunity.core.faults import FaultClass, classify_exception
from contextunity.core.parsing import json_dumps
from contextunity.core.types import JsonDict, JsonValue, is_json_dict

from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.tenant_resolution import resolve_token_tenant
from contextunity.router.cortex.types import GraphState, StateUpdate

NodeRole = Literal["planner", "worker", "terminal", "router"]
NODE_ROLES: tuple[NodeRole, ...] = ("planner", "worker", "terminal", "router")


class NodeExecutionObservation(TypedDict):
    """Canonical Router node-completion evidence recorded as a BrainSynapse."""

    tenant_id: str
    agent_id: str
    action_type: Literal["node_execution"]
    action_data: JsonDict
    content_hash: str
    graph_name: str | None
    graph_run_id: str | None
    node_id: str
    node_name: str
    node_role: NodeRole
    scope_path: str
    context_summary: str
    client_id: str | None
    fault_class: FaultClass | None
    status: Literal["active"]
    metadata: JsonDict


def is_node_role(value: object) -> TypeGuard[NodeRole]:
    return value in NODE_ROLES


def _metadata_str(state: GraphState, key: str) -> str | None:
    value = state.get("metadata", {}).get(key)
    if isinstance(value, str) and value:
        return value
    return None


def _state_str(state: GraphState, key: str) -> str | None:
    value = state.get(key)
    if isinstance(value, str) and value:
        return value
    return None


def _safe_label(value: str | None, *, fallback: str) -> str:
    raw = value or fallback
    label = re.sub(r"[^A-Za-z0-9_]+", "_", raw).strip("_")
    return label or fallback


def build_node_scope_path(tenant_id: str, graph_name: str | None, node_name: str) -> str:
    """Return the canonical node scope path used for BrainSynapse Q evidence."""
    return ".".join(
        (
            _safe_label(tenant_id, fallback="tenant"),
            _safe_label(graph_name, fallback="graph"),
            _safe_label(node_name, fallback="node"),
        )
    )


def _resolve_tenant_id(state: GraphState, token: ContextToken) -> str:
    """Resolve the tenant evidence is attributed to — fail-closed.

    Evidence must never be written under a tenant the token does not grant,
    and never silently re-attributed to a different tenant than the state
    names: both would corrupt per-tenant learning. When the state names no
    tenant and the token allows several (or none), attribution is ambiguous
    and recording is refused rather than guessed.
    """
    state_tenant = _state_str(state, "tenant_id") or _metadata_str(state, "tenant_id")
    return resolve_token_tenant(
        token,
        requested_tenant_id=state_tenant,
        boundary="Node observation",
    )


def _resolve_node_role(node_name: str, node_spec: CompilerNodeSpec) -> NodeRole:
    config = node_spec.get("config", {})
    config_role = config.get("node_role")
    for value in (node_spec.get("node_role"), config_role):
        if is_node_role(value):
            return value
    if node_name.startswith("_"):
        return "router"
    node_type = node_spec.get("type")
    if node_type == "llm":
        return "planner"
    return "worker"


def _result_keys(result: StateUpdate | None) -> list[str]:
    if result is None:
        return []
    return sorted(key for key in result if not key.startswith("__"))


def _selected_model_from_result(result: StateUpdate | None) -> str | None:
    if result is None:
        return None
    dynamic = result.get("dynamic")
    if not is_json_dict(dynamic):
        return None
    conductor = dynamic.get("conductor")
    if not is_json_dict(conductor):
        return None
    selected = conductor.get("selected_model")
    return selected.strip() if isinstance(selected, str) and selected.strip() else None


def _hash_json(payload: JsonDict) -> str:
    return sha256(json_dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _json_string_list(values: list[str]) -> list[JsonValue]:
    return [value for value in values]


def build_node_execution_observation(
    *,
    node_name: str,
    node_spec: CompilerNodeSpec,
    state: GraphState,
    token: ContextToken,
    started_at: float,
    result: StateUpdate | None,
    error: BaseException | None,
) -> NodeExecutionObservation:
    """Build sanitized, bounded evidence for a completed secure-node execution."""
    success = error is None
    duration_ms = max(0, int((perf_counter() - started_at) * 1000))
    keys = _result_keys(result)
    fault_class = classify_exception(error) if error is not None else None
    error_type = error.__class__.__name__ if error is not None else None
    tenant_id = _resolve_tenant_id(state, token)
    graph_name = _metadata_str(state, "graph_name")
    graph_run_id = _state_str(state, "trace_id") or _metadata_str(state, "langfuse_trace_id")
    node_role = _resolve_node_role(node_name, node_spec)
    action_data: JsonDict = {
        "success": success,
        "duration_ms": duration_ms,
        "result_keys": _json_string_list(keys),
        "error_type": error_type,
    }
    # Model id for CheapestViable Q evidence (task type x node role x model).
    selected_model = _selected_model_from_result(result)
    if selected_model:
        action_data["model_id"] = selected_model
    else:
        model_raw = node_spec.get("model")
        if isinstance(model_raw, str) and model_raw.strip():
            action_data["model_id"] = model_raw.strip()
        config = node_spec.get("config", {})
        if "model_id" not in action_data and is_json_dict(config):
            cfg_model = config.get("model") or config.get("model_id")
            if isinstance(cfg_model, str) and cfg_model.strip():
                action_data["model_id"] = cfg_model.strip()
    metadata_model = _metadata_str(state, "model_id") or _metadata_str(state, "model")
    if metadata_model and "model_id" not in action_data:
        action_data["model_id"] = metadata_model
    content_hash = _hash_json(
        {
            "tenant_id": tenant_id,
            "graph_name": graph_name,
            "graph_run_id": graph_run_id,
            "node_name": node_name,
            "success": success,
            "fault_class": fault_class,
            "action_data": action_data,
        }
    )
    agent_id = _metadata_str(state, "agent_id") or token.user_id or f"node:{node_name}"
    client_id = _metadata_str(state, "platform") or _state_str(state, "platform")
    scope_path = build_node_scope_path(tenant_id, graph_name, node_name)
    summary = (
        f"node_execution success={str(success).lower()} "
        f"result_keys={','.join(keys) or '-'} error_type={error_type or '-'}"
    )
    idempotency_run = graph_run_id or _hash_json({"token_id": token.token_id})[:16]
    metadata: JsonDict = {
        "source": "router.secure_node",
        "phase": 2,
        "duration_ms": duration_ms,
        "idempotency_key": f"node_execution:{idempotency_run}:{node_name}:{content_hash[:16]}",
    }
    node_meta = node_spec.get("meta")
    if is_json_dict(node_meta):
        metadata["node_meta"] = node_meta
    return {
        "tenant_id": tenant_id,
        "agent_id": agent_id,
        "action_type": "node_execution",
        "action_data": action_data,
        "content_hash": content_hash,
        "graph_name": graph_name,
        "graph_run_id": graph_run_id,
        "node_id": node_name,
        "node_name": node_name,
        "node_role": node_role,
        "scope_path": scope_path,
        "context_summary": summary[:512],
        "client_id": client_id,
        "fault_class": fault_class,
        "status": "active",
        "metadata": metadata,
    }


__all__ = [
    "NodeExecutionObservation",
    "NodeRole",
    "build_node_scope_path",
    "build_node_execution_observation",
    "is_node_role",
]

"""Resolve one immutable C0∩C1 RouterCensor policy at secured ingress."""

from __future__ import annotations

import hashlib
import json

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.models import RouterVerdictConfig
from contextunity.core.types import is_json_dict

from contextunity.router.core.config.main import VerdictSettings
from contextunity.router.cortex.router_censor import GraphRunControlPolicy
from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.observability.run_evidence import EvidenceHash


def _active_verdict_config(
    project_config: RegisteredProjectConfig,
    graph_id: str,
) -> RouterVerdictConfig:
    graph_map = project_config.get("graph")
    if not graph_map:
        raise ConfigurationError(message="mid-exec verdict requires the active graph config")
    graph_key = graph_id.rsplit(":", 1)[-1]
    project_id = project_config.get("project_id")
    if not isinstance(project_id, str) or graph_id != f"project:{project_id}:{graph_key}":
        raise ConfigurationError(message="mid-exec verdict graph identity is not project-bound")
    entry = graph_map.get(graph_key)
    if not is_json_dict(entry):
        raise ConfigurationError(message="mid-exec verdict active graph is not registered")
    config = entry.get("config")
    if not is_json_dict(config):
        raise ConfigurationError(message="mid-exec verdict active graph config is missing")
    raw = config.get("verdict")
    if not is_json_dict(raw):
        raise ConfigurationError(message="mid-exec verdict verifier_ref is required")
    try:
        parsed = RouterVerdictConfig.model_validate(raw)
    except ValueError as exc:
        raise ConfigurationError(message="mid-exec verdict C1 config is invalid") from exc
    if parsed.verifier_ref is None:
        return parsed
    if not parsed.verifier_ref.startswith("node:"):
        raise ConfigurationError(message="mid-exec verdict verifier_ref must use node:<name>")
    verifier_name = parsed.verifier_ref.removeprefix("node:")
    nodes = entry.get("nodes")
    if not isinstance(nodes, list) or not any(
        is_json_dict(node) and node.get("name") == verifier_name for node in nodes
    ):
        raise ConfigurationError(
            message="mid-exec verdict verifier_ref must name a registered secured node"
        )
    return parsed


def _narrow_int(name: str, c1: int | None, c0: int) -> int:
    if c1 is not None and c1 > c0:
        raise ConfigurationError(message=f"mid-exec verdict {name} cannot widen C0")
    return c0 if c1 is None else c1


def _narrow_float(name: str, c1: float | None, c0: float) -> float:
    if c1 is not None and c1 > c0:
        raise ConfigurationError(message=f"mid-exec verdict {name} cannot widen C0")
    return c0 if c1 is None else c1


def _policy_digest(fields: dict[str, object]) -> EvidenceHash:
    encoded = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return EvidenceHash(hashlib.sha256(encoded).hexdigest())


def resolve_graph_run_control_policy(
    *,
    c0: VerdictSettings,
    project_config: RegisteredProjectConfig,
    graph_id: str,
) -> GraphRunControlPolicy | None:
    """Intersect project limits with operator ceilings; C1 cannot enable or widen."""
    if not c0.mid_exec_enabled:
        return None
    c1 = _active_verdict_config(project_config, graph_id)
    if c1.verifier_ref is None:
        raise ConfigurationError(message="mid-exec verdict verifier_ref is required")

    allowed_actions = c0.allowed_actions
    if c1.allowed_actions is not None:
        proposed = frozenset(c1.allowed_actions)
        if not proposed.issubset(c0.allowed_actions):
            raise ConfigurationError(message="mid-exec verdict actions cannot widen C0")
        if "abort_hard" not in proposed:
            raise ConfigurationError(message="mid-exec verdict actions must retain abort_hard")
        allowed_actions = proposed

    max_provider_attempts = _narrow_int(
        "max_provider_attempts", c1.max_provider_attempts, c0.max_provider_attempts
    )
    max_node_attempts = _narrow_int("max_node_attempts", c1.max_node_attempts, c0.max_node_attempts)
    max_graph_cycles = _narrow_int("max_graph_cycles", c1.max_graph_cycles, c0.max_graph_cycles)
    max_side_effect_attempts = _narrow_int(
        "max_side_effect_attempts",
        c1.max_side_effect_attempts,
        c0.max_side_effect_attempts,
    )
    max_input_tokens = _narrow_int("max_input_tokens", c1.max_input_tokens, c0.max_input_tokens)
    max_output_tokens = _narrow_int("max_output_tokens", c1.max_output_tokens, c0.max_output_tokens)
    max_cost_micros = _narrow_int("max_cost_micros", c1.max_cost_micros, c0.max_cost_micros)
    max_wall_time_ms = int(
        _narrow_float(
            "max_wall_time_seconds",
            c1.max_wall_time_seconds,
            c0.max_wall_time_seconds,
        )
        * 1_000
    )
    stagnation_window = _narrow_int("stagnation_window", c1.stagnation_window, c0.stagnation_window)
    low_q_threshold = _narrow_float("low_q_threshold", c1.low_q_threshold, c0.low_q_threshold)
    digest_fields: dict[str, object] = {
        "policy_version": "contextunity.graph-run-control/v1",
        "verifier_ref": c1.verifier_ref,
        "max_provider_attempts": max_provider_attempts,
        "max_node_attempts": max_node_attempts,
        "max_graph_cycles": max_graph_cycles,
        "max_side_effect_attempts": max_side_effect_attempts,
        "max_input_tokens": max_input_tokens,
        "max_output_tokens": max_output_tokens,
        "max_cost_micros": max_cost_micros,
        "max_wall_time_ms": max_wall_time_ms,
        "stagnation_window": stagnation_window,
        "low_q_threshold": low_q_threshold,
        "allowed_actions": sorted(allowed_actions),
    }
    try:
        return GraphRunControlPolicy(
            policy_version="contextunity.graph-run-control/v1",
            policy_digest=_policy_digest(digest_fields),
            verifier_ref=c1.verifier_ref,
            max_provider_attempts=max_provider_attempts,
            max_node_attempts=max_node_attempts,
            max_graph_cycles=max_graph_cycles,
            max_side_effect_attempts=max_side_effect_attempts,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            max_cost_micros=max_cost_micros,
            max_wall_time_ms=max_wall_time_ms,
            stagnation_window=stagnation_window,
            low_q_threshold=low_q_threshold,
            allowed_actions=allowed_actions,
        )
    except ValueError as exc:
        raise ConfigurationError(message="mid-exec verdict resolved policy is invalid") from exc


__all__ = ["resolve_graph_run_control_policy"]

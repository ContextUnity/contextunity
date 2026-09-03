"""C0∩C1 GraphRunControlPolicy resolution tests."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import JsonValue

from contextunity.router.core.config import VerdictSettings
from contextunity.router.cortex.router_censor_config import resolve_graph_run_control_policy
from contextunity.router.cortex.types import RegisteredProjectConfig


def _c0() -> VerdictSettings:
    return VerdictSettings(
        mid_exec_enabled=True,
        max_provider_attempts=8,
        max_node_attempts=20,
        max_graph_cycles=10,
        max_side_effect_attempts=6,
        max_input_tokens=1_000,
        max_output_tokens=500,
        max_cost_micros=50_000,
        max_wall_time_seconds=60,
        stagnation_window=5,
        low_q_threshold=0.4,
    )


def _project(verdict: dict[str, JsonValue] | None = None) -> RegisteredProjectConfig:
    config: dict[str, JsonValue] = {}
    if verdict is not None:
        config["verdict"] = verdict
    return {
        "project_id": "project-1",
        "registration_hash": "a" * 64,
        "graph": {
            "graph-1": {
                "config": config,
                "nodes": [
                    {"name": "deterministic_verifier", "type": "function"},
                    {"name": "verifier", "type": "function"},
                ],
            }
        },
    }


def test_gate_off_returns_no_policy_and_does_not_require_c1() -> None:
    assert (
        resolve_graph_run_control_policy(
            c0=VerdictSettings(mid_exec_enabled=False),
            project_config=_project(),
            graph_id="project:project-1:graph-1",
        )
        is None
    )


def test_enabled_policy_intersects_c1_with_c0_ceilings() -> None:
    c0 = _c0()
    project = _project(
        {
            "verifier_ref": "node:deterministic_verifier",
            "max_provider_attempts": 4,
            "max_node_attempts": 12,
            "max_graph_cycles": 6,
            "max_side_effect_attempts": 3,
            "max_input_tokens": 800,
            "max_output_tokens": 400,
            "max_cost_micros": 40_000,
            "max_wall_time_seconds": 30,
            "stagnation_window": 3,
            "low_q_threshold": 0.3,
            "allowed_actions": [
                "continue",
                "degrade",
                "retry",
                "request_replan",
                "abort_soft",
                "abort_hard",
                "request_human_review",
            ],
        }
    )

    policy = resolve_graph_run_control_policy(
        c0=c0,
        project_config=project,
        graph_id="project:project-1:graph-1",
    )

    assert policy is not None
    assert policy.verifier_ref == "node:deterministic_verifier"
    assert policy.max_provider_attempts == 4
    assert policy.max_node_attempts == 12
    assert policy.max_graph_cycles == 6
    assert policy.max_side_effect_attempts == 3
    assert policy.max_wall_time_ms == 30_000
    assert policy.stagnation_window == 3
    assert policy.low_q_threshold == 0.3
    assert policy.policy_digest.value != ""


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_provider_attempts", 9),
        ("max_node_attempts", 21),
        ("max_graph_cycles", 11),
        ("max_side_effect_attempts", 7),
        ("max_input_tokens", 1_001),
        ("max_output_tokens", 501),
        ("max_cost_micros", 50_001),
        ("max_wall_time_seconds", 61),
        ("stagnation_window", 6),
        ("low_q_threshold", 0.5),
    ],
)
def test_c1_cannot_widen_c0(field: str, value: int | float) -> None:
    verdict: dict[str, JsonValue] = {
        "verifier_ref": "node:deterministic_verifier",
        field: value,
    }
    with pytest.raises(ConfigurationError, match="cannot widen C0"):
        resolve_graph_run_control_policy(
            c0=_c0(),
            project_config=_project(verdict),
            graph_id="project:project-1:graph-1",
        )


def test_enabled_policy_requires_registered_verifier_and_exact_graph() -> None:
    with pytest.raises(ConfigurationError, match="verifier_ref"):
        resolve_graph_run_control_policy(
            c0=VerdictSettings(mid_exec_enabled=True),
            project_config=_project({}),
            graph_id="project:project-1:graph-1",
        )
    with pytest.raises(ConfigurationError, match="active graph"):
        resolve_graph_run_control_policy(
            c0=VerdictSettings(mid_exec_enabled=True),
            project_config=_project({"verifier_ref": "node:verifier"}),
            graph_id="project:project-1:other",
        )
    with pytest.raises(ConfigurationError, match="registered secured node"):
        resolve_graph_run_control_policy(
            c0=VerdictSettings(mid_exec_enabled=True),
            project_config=_project({"verifier_ref": "node:not_registered"}),
            graph_id="project:project-1:graph-1",
        )
    with pytest.raises(ConfigurationError, match="project-bound"):
        resolve_graph_run_control_policy(
            c0=VerdictSettings(mid_exec_enabled=True),
            project_config=_project({"verifier_ref": "node:verifier"}),
            graph_id="project:other-project:graph-1",
        )


def test_c1_cannot_add_an_action_outside_c0() -> None:
    c0 = VerdictSettings(
        mid_exec_enabled=True,
        allowed_actions=frozenset({"continue", "abort_hard"}),
    )
    with pytest.raises(ConfigurationError, match="actions cannot widen C0"):
        resolve_graph_run_control_policy(
            c0=c0,
            project_config=_project(
                {
                    "verifier_ref": "node:verifier",
                    "allowed_actions": ["continue", "retry", "abort_hard"],
                }
            ),
            graph_id="project:project-1:graph-1",
        )


pytestmark = pytest.mark.ordinary

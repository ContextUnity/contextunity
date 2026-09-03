"""Configuration boundary tests for the temporary runtime-evidence gate."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from contextunity.router.core.config import (
    AgenticGuidanceSettings,
    RouterConfig,
    VerdictSettings,
    load_config,
)


def test_runtime_evidence_gate_defaults_on_and_has_no_env_mapping(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "router.toml"
    config_path.write_text("", encoding="utf-8")
    monkeypatch.setenv("CU_ROUTER_RUNTIME_EVIDENCE_V1", "true")

    assert RouterConfig().runtime_evidence_v1 is True
    assert load_config(str(config_path)).runtime_evidence_v1 is True


def test_federated_delivery_limits_have_explicit_defaults_and_c0_env_resolution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "router.toml"
    config_path.write_text("", encoding="utf-8")
    defaults = RouterConfig().federated_delivery
    assert defaults.max_pending_per_project == 128
    assert defaults.max_message_bytes == 256 * 1024
    assert defaults.ack_timeout_seconds == 5.0
    assert defaults.resume_window_seconds == 300
    assert defaults.max_resume_attempts == 1

    monkeypatch.setenv("CU_ROUTER_FEDERATED_DELIVERY_MAX_PENDING", "7")
    monkeypatch.setenv("CU_ROUTER_FEDERATED_DELIVERY_MAX_MESSAGE_BYTES", "8192")
    monkeypatch.setenv("CU_ROUTER_FEDERATED_DELIVERY_ACK_TIMEOUT_SECONDS", "2.5")
    monkeypatch.setenv("CU_ROUTER_FEDERATED_DELIVERY_RESUME_WINDOW_SECONDS", "90")
    monkeypatch.setenv("CU_ROUTER_FEDERATED_DELIVERY_MAX_RESUME_ATTEMPTS", "2")
    resolved = load_config(str(config_path)).federated_delivery
    assert resolved.max_pending_per_project == 7
    assert resolved.max_message_bytes == 8192
    assert resolved.ack_timeout_seconds == 2.5
    assert resolved.resume_window_seconds == 90
    assert resolved.max_resume_attempts == 2


def test_task_dag_lifecycle_gate_defaults_off_and_resolves_only_from_c0(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "router.toml"
    config_path.write_text("", encoding="utf-8")
    monkeypatch.setenv("CU_ROUTER_TASK_DAG_LIFECYCLE_V1", "true")

    assert RouterConfig().task_dag_lifecycle_v1 is False
    assert load_config(str(config_path)).task_dag_lifecycle_v1 is True


def test_mid_exec_verdict_defaults_off_and_resolves_bounded_c0_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "router.toml"
    config_path.write_text("", encoding="utf-8")
    defaults = RouterConfig().verdict
    assert defaults.mid_exec_enabled is False
    assert defaults.max_provider_attempts == 8
    assert defaults.max_node_attempts == 64
    assert defaults.stagnation_window == 3

    monkeypatch.setenv("CU_ROUTER_VERDICT_MID_EXEC_ENABLED", "true")
    monkeypatch.setenv("CU_ROUTER_VERDICT_MAX_PROVIDER_ATTEMPTS", "3")
    monkeypatch.setenv("CU_ROUTER_VERDICT_MAX_NODE_ATTEMPTS", "5")
    monkeypatch.setenv("CU_ROUTER_VERDICT_STAGNATION_WINDOW", "2")
    resolved = load_config(str(config_path)).verdict
    assert resolved.mid_exec_enabled is True
    assert resolved.max_provider_attempts == 3
    assert resolved.max_node_attempts == 5
    assert resolved.stagnation_window == 2

    with pytest.raises(ValidationError):
        VerdictSettings(stagnation_window=0)
    with pytest.raises(ValidationError, match="final verdict requires mid-exec"):
        VerdictSettings(mid_exec_enabled=False, final_enabled=True)
    assert VerdictSettings(mid_exec_enabled=True, final_enabled=True).final_enabled is True


def test_agentic_guidance_release_is_mandatory_c0_and_supports_signed_lkg(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "router.toml"
    config_path.write_text("", encoding="utf-8")

    assert RouterConfig().agentic_guidance.release_id == "2026.07.1"
    monkeypatch.setenv("CU_ROUTER_AGENTIC_GUIDANCE_RELEASE_ID", "2026.07.0")
    assert load_config(str(config_path)).agentic_guidance.release_id == "2026.07.0"

    monkeypatch.setenv("CU_ROUTER_AGENTIC_GUIDANCE_RELEASE_ID", "untrusted")
    with pytest.raises(ValueError, match="unknown agentic guidance release"):
        load_config(str(config_path))

    with pytest.raises(ValidationError, match="Extra inputs"):
        AgenticGuidanceSettings.model_validate(
            {"release_id": "2026.07.1", "purpose": "agentic_execution"}
        )


def test_task_dag_chronos_limits_are_bounded_c0_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "router.toml"
    config_path.write_text("", encoding="utf-8")
    defaults = RouterConfig().task_dag_chronos
    assert defaults.max_wall_time_seconds == 60.0
    assert defaults.max_node_attempts == 64
    assert defaults.max_graph_cycles == 64

    monkeypatch.setenv("CU_ROUTER_TASK_DAG_CHRONOS_MAX_WALL_TIME_SECONDS", "2.5")
    monkeypatch.setenv("CU_ROUTER_TASK_DAG_CHRONOS_MAX_NODE_ATTEMPTS", "3")
    monkeypatch.setenv("CU_ROUTER_TASK_DAG_CHRONOS_MAX_GRAPH_CYCLES", "4")
    resolved = load_config(str(config_path)).task_dag_chronos
    assert resolved.max_wall_time_seconds == 2.5
    assert resolved.max_node_attempts == 3
    assert resolved.max_graph_cycles == 4


pytestmark = pytest.mark.ordinary

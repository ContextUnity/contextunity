"""Terminal trace payload contract cases."""

from __future__ import annotations

import pytest
from contextunity.core.narrowing import (
    as_json_dict,
    as_json_dict_list,
    json_dict_list_as_json,
)
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from services.brain.tests._payload_terminal_fixtures import (
    empty_control_evidence,
    terminal_trace_wire,
)

from contextunity.brain.payloads import LogTracePayload
from contextunity.brain.payloads.memory import TerminalExecutionTracePayload


class TerminalContractCases:
    """Behavior-preserving terminal trace cases."""

    @staticmethod
    def _empty_control_evidence(
        *,
        fault_refs: list[str] | None = None,
        effect_receipt_refs: list[str] | None = None,
    ) -> JsonDict:
        return empty_control_evidence(
            fault_refs=fault_refs,
            effect_receipt_refs=effect_receipt_refs,
        )

    @staticmethod
    def _wire() -> JsonDict:
        return terminal_trace_wire()

    @staticmethod
    def _terminal(wire: JsonDict) -> TerminalExecutionTracePayload:
        """Parse the public terminal payload contract and narrow its required result."""
        terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace
        assert terminal is not None
        return terminal

    def test_accepts_v1_terminal_reason_during_ordered_v2_rollout(self) -> None:
        wire = self._wire()
        wire["schema_version"] = "contextunity.execution-trace/v1"
        wire["terminal_reason"] = "completed"

        terminal = self._terminal(wire)

        assert terminal.schema_version == "contextunity.execution-trace/v1"

    def test_accepts_closed_guidance_evidence_and_rejects_content(self) -> None:
        wire = self._wire()
        wire["steps"] = json_dict_list_as_json(
            [
                {
                    "sequence": 0,
                    "attempt_id": "33333333-3333-4333-8333-333333333333",
                    "kind": "model",
                    "name": "test/model",
                    "status": "succeeded",
                    "duration_ms": 1,
                    "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    "guidance_evidence": {
                        "origin": "graph_llm_node",
                        "purpose": "agentic_reasoning",
                        "mode": "required",
                        "outcome": "applied_once",
                        "policy_version": "v1",
                        "policy_digest": "b1c8f3995fae62701ab5a955083d6ba7b211d7a6f371cf4e67c061e3580a6e8b",
                        "descriptor": {
                            "artifact_id": "core.agentic-ethos",
                            "artifact_version": "v1",
                            "content_digest": "176ed2a85316a932a2f88a90d2f987e5d2855aeb2038379a74dbbcabbd563cd1",
                            "release_id": "2026.07.1",
                        },
                    },
                }
            ]
        )

        terminal = self._terminal(wire)
        evidence = terminal.steps[0].guidance_evidence
        assert evidence is not None
        assert evidence.outcome == "applied_once"

        for schema_version, terminal_reason in (
            ("contextunity.execution-trace/v1", "completed"),
            ("contextunity.execution-trace/v2", "verified_success"),
        ):
            wire["schema_version"] = schema_version
            wire["terminal_reason"] = terminal_reason
            with pytest.raises(ValidationError, match="requires execution trace v3"):
                LogTracePayload.model_validate({"terminal_trace": wire})
        wire["schema_version"] = "contextunity.execution-trace/v3"
        wire["terminal_reason"] = "verified_success"

        guidance = as_json_dict(as_json_dict_list(wire["steps"])[0]["guidance_evidence"])
        raw_sentinel = "RAW_GUIDANCE_SENTINEL_must_never_persist"
        guidance["content"] = raw_sentinel
        with pytest.raises(ValidationError, match="Extra inputs") as raw_error:
            LogTracePayload.model_validate({"terminal_trace": wire})
        assert raw_sentinel not in str(raw_error.value)
        guidance.pop("content")

        descriptor = as_json_dict(guidance["descriptor"])
        descriptor["content_digest"] = "0" * 64
        with pytest.raises(ValidationError, match="trusted release"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        descriptor["content_digest"] = (
            "176ed2a85316a932a2f88a90d2f987e5d2855aeb2038379a74dbbcabbd563cd1"
        )
        descriptor["release_id"] = "untrusted"
        with pytest.raises(ValidationError, match="unknown agentic guidance release descriptor"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        descriptor["release_id"] = "2026.07.1"

        guidance["purpose"] = "classification"
        guidance["mode"] = "forbidden"
        guidance["outcome"] = "not_applicable"
        guidance["descriptor"] = None
        with pytest.raises(ValidationError, match="origin and purpose"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_v4_accepts_only_matching_raw_content_free_model_artifact_ref(self) -> None:
        wire = self._wire()
        attempt_id = "33333333-3333-4333-8333-333333333333"
        wire["schema_version"] = "contextunity.execution-trace/v4"
        wire["terminal_reason"] = "verified_success"
        wire["steps"] = json_dict_list_as_json(
            [
                {
                    "sequence": 0,
                    "attempt_id": attempt_id,
                    "invocation_id": "55555555-5555-4555-8555-555555555555",
                    "kind": "model",
                    "name": "test/model",
                    "status": "succeeded",
                    "duration_ms": 1,
                    "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    "guidance_evidence": {
                        "origin": "graph_llm_node",
                        "purpose": "agentic_reasoning",
                        "mode": "required",
                        "outcome": "applied_once",
                        "policy_version": "v1",
                        "policy_digest": "b1c8f3995fae62701ab5a955083d6ba7b211d7a6f371cf4e67c061e3580a6e8b",
                        "descriptor": {
                            "artifact_id": "core.agentic-ethos",
                            "artifact_version": "v1",
                            "content_digest": "176ed2a85316a932a2f88a90d2f987e5d2855aeb2038379a74dbbcabbd563cd1",
                            "release_id": "2026.07.1",
                        },
                    },
                    "artifact_ref": {
                        "artifact_id": "44444444-4444-4444-8444-444444444444",
                        "identity": {
                            "tenant_id": "tenant-a",
                            "project_id": "project-a",
                            "user_id": "user-a",
                            "trace_id": wire["trace_id"],
                            "graph_run_id": wire["graph_run_id"],
                            "invocation_id": "55555555-5555-4555-8555-555555555555",
                            "provider_attempt_id": attempt_id,
                            "artifact_kind": "model_io",
                        },
                        "capture_state": "captured",
                        "storage_state": "hot",
                        "content_digest": "hmac-sha256:" + "a" * 64,
                        "request_bytes": 4,
                        "response_bytes": 2,
                    },
                }
            ]
        )

        terminal = self._terminal(wire)
        assert terminal.steps[0].artifact_ref is not None

        raw_sentinel = "RAW_MODEL_CONTENT_must_not_enter_trace"
        step = as_json_dict_list(wire["steps"])[0]
        artifact_ref = as_json_dict(step["artifact_ref"])
        artifact_ref["content"] = raw_sentinel
        with pytest.raises(ValidationError, match="Extra inputs") as exc:
            LogTracePayload.model_validate({"terminal_trace": wire})
        assert raw_sentinel not in str(exc.value)
        artifact_ref.pop("content")

        identity = as_json_dict(artifact_ref["identity"])
        identity["provider_attempt_id"] = "66666666-6666-4666-8666-666666666666"
        with pytest.raises(ValidationError, match="does not match model attempt"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        identity["provider_attempt_id"] = attempt_id
        identity["tenant_id"] = "tenant-b"
        with pytest.raises(ValidationError, match="terminal trace identity"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        identity["tenant_id"] = "tenant-a"
        identity["user_id"] = "user-b"
        with pytest.raises(ValidationError, match="terminal trace identity"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        identity["user_id"] = "user-a"
        step["invocation_id"] = "77777777-7777-4777-8777-777777777777"
        with pytest.raises(ValidationError, match="does not match model invocation"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_v5_accepts_only_closed_control_steps_and_rejects_raw_content(self) -> None:
        wire = self._wire()
        wire["schema_version"] = "contextunity.execution-trace/v5"
        wire["control_evidence"] = self._empty_control_evidence()
        wire["steps"] = json_dict_list_as_json(
            [
                {
                    "sequence": 0,
                    "attempt_id": "33333333-3333-4333-8333-333333333339",
                    "kind": "control",
                    "name": "router_censor",
                    "status": "succeeded",
                    "duration_ms": 0,
                    "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    "control_action": "continue",
                    "control_reason": "policy_continue",
                    "evidence_refs": ["policy:" + "a" * 64, "verifier:node:verifier"],
                }
            ]
        )

        terminal = self._terminal(wire)
        assert terminal.steps[0].control_action == "continue"

        wire["schema_version"] = "contextunity.execution-trace/v4"
        with pytest.raises(ValidationError, match="control steps require execution trace v5"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        wire["schema_version"] = "contextunity.execution-trace/v5"
        step = as_json_dict_list(wire["steps"])[0]
        step["control_reason"] = "caller_invented_reason"
        with pytest.raises(ValidationError, match="control_reason"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        step["control_reason"] = "policy_continue"
        raw_sentinel = "RAW_CONTROL_PAYLOAD_must_never_persist"
        step["payload"] = raw_sentinel
        with pytest.raises(ValidationError, match="Extra inputs") as error:
            LogTracePayload.model_validate({"terminal_trace": wire})
        assert raw_sentinel not in str(error.value)

    def test_v5_rejects_raw_or_unbounded_control_evidence_refs(self) -> None:
        wire = self._wire()
        wire["schema_version"] = "contextunity.execution-trace/v5"
        wire["control_evidence"] = self._empty_control_evidence()
        raw_sentinel = "RAW_SECRET_bearer_user@example.com"
        wire["steps"] = json_dict_list_as_json(
            [
                {
                    "sequence": 0,
                    "attempt_id": "33333333-3333-4333-8333-333333333339",
                    "kind": "control",
                    "name": "router_censor",
                    "status": "succeeded",
                    "duration_ms": 0,
                    "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    "control_action": "continue",
                    "control_reason": "policy_continue",
                    "evidence_refs": [raw_sentinel * 10_000],
                }
            ]
        )

        with pytest.raises(ValidationError, match="evidence_refs") as error:
            LogTracePayload.model_validate({"terminal_trace": wire})
        assert raw_sentinel not in str(error.value)

        for raw_ref in ("email:user@example.com", "secret:sk-live-123456789"):
            as_json_dict_list(wire["steps"])[0]["evidence_refs"] = [raw_ref]
            with pytest.raises(ValidationError, match="unsupported closed reference") as error:
                LogTracePayload.model_validate({"terminal_trace": wire})
            assert raw_ref not in str(error.value)

    def test_v5_replan_requires_root_evidence_and_matching_lineage_refs(self) -> None:
        wire = self._wire()
        wire.update(
            {
                "schema_version": "contextunity.execution-trace/v5",
                "plan_id": "plan-1",
                "plan_revision": 1,
                "terminal_status": "failed",
                "terminal_reason": "replan_requested",
                "control_evidence": self._empty_control_evidence(
                    fault_refs=["44444444-4444-4444-8444-444444444444"],
                    effect_receipt_refs=["55555555-5555-4555-8555-555555555555"],
                ),
            }
        )
        wire["steps"] = json_dict_list_as_json(
            [
                {
                    "sequence": 0,
                    "attempt_id": "33333333-3333-4333-8333-333333333339",
                    "kind": "control",
                    "name": "router_censor",
                    "status": "succeeded",
                    "duration_ms": 0,
                    "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    "control_action": "request_replan",
                    "control_reason": "stagnation_detected",
                    "evidence_refs": [
                        "policy:" + "a" * 64,
                        "verifier:node:verifier",
                        "fault:44444444-4444-4444-8444-444444444444",
                        "effect:55555555-5555-4555-8555-555555555555",
                    ],
                    "replan_request": {
                        "run_id": wire["graph_run_id"],
                        "reason": "stagnation_detected",
                        "verifier_ref": "node:verifier",
                        "policy_digest": "a" * 64,
                        "plan_id": "plan-1",
                        "plan_revision": 1,
                        "failed_task_ids": [],
                        "stalled_task_ids": [],
                        "remaining_provider_attempts": 1,
                        "remaining_node_attempts": 1,
                        "remaining_graph_cycles": 1,
                        "remaining_side_effect_attempts": 1,
                        "remaining_input_tokens": 1,
                        "remaining_output_tokens": 1,
                        "remaining_cost_micros": 1,
                        "remaining_wall_time_ms": 1,
                        "fault_refs": ["44444444-4444-4444-8444-444444444444"],
                        "effect_receipt_refs": ["55555555-5555-4555-8555-555555555555"],
                        "progress_hashes": [],
                        "stagnation_hashes": ["b" * 64],
                    },
                }
            ]
        )
        LogTracePayload.model_validate({"terminal_trace": wire})

        control = wire.pop("control_evidence")
        with pytest.raises(ValidationError, match="control evidence"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        wire["control_evidence"] = control

        replan = as_json_dict(as_json_dict_list(wire["steps"])[0]["replan_request"])
        replan["plan_id"] = "other-plan"
        with pytest.raises(ValidationError, match="plan lineage"):
            LogTracePayload.model_validate({"terminal_trace": wire})
        replan["plan_id"] = "plan-1"

        replan["fault_refs"] = ["66666666-6666-4666-8666-666666666666"]
        with pytest.raises(ValidationError, match="fault refs"):
            LogTracePayload.model_validate({"terminal_trace": wire})

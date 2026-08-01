"""Terminal trace payload contract cases."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.brain.payloads import (
    LogTracePayload,
)


class TerminalRejectionCases:
    """Behavior-preserving terminal trace cases."""

    @staticmethod
    def _empty_control_evidence(
        *,
        fault_refs: list[str] | None = None,
        effect_receipt_refs: list[str] | None = None,
    ) -> dict[str, object]:
        return {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 0,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "fault_refs": fault_refs or [],
            "effect_receipt_refs": effect_receipt_refs or [],
        }

    @staticmethod
    def _wire() -> dict[str, object]:
        return {
            "schema_version": "contextunity.execution-trace/v3",
            "trace_id": "11111111-1111-4111-8111-111111111111",
            "graph_run_id": "22222222-2222-4222-8222-222222222222",
            "tenant_id": "tenant-a",
            "agent_id": "router-agent",
            "project_id": "project-a",
            "graph_name": "graph-a",
            "terminal_status": "succeeded",
            "terminal_reason": "verified_success",
            "duration_ms": 1,
            "steps": [],
            "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
            "digest": "a" * 64,
        }

    def test_v3_rejects_guidance_on_non_model_and_missing_logical_evidence(self) -> None:
        wire = self._wire()
        evidence = {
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
        }
        step = {
            "sequence": 0,
            "attempt_id": "33333333-3333-4333-8333-333333333333",
            "kind": "node",
            "name": "test/node",
            "status": "succeeded",
            "duration_ms": 1,
            "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
            "guidance_evidence": evidence,
        }
        wire["steps"] = [step]
        with pytest.raises(ValidationError, match="allowed only on model steps"):
            LogTracePayload.model_validate({"terminal_trace": wire})

        step["kind"] = "model"
        step.pop("guidance_evidence")
        with pytest.raises(ValidationError, match="logical model step requires"):
            LogTracePayload.model_validate({"terminal_trace": wire})

        step["guidance_evidence"] = evidence
        child = {
            "sequence": 1,
            "attempt_id": "44444444-4444-4444-8444-444444444444",
            "parent_attempt_id": step["attempt_id"],
            "kind": "model",
            "name": "test/provider-child",
            "status": "succeeded",
            "duration_ms": 1,
            "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
            "guidance_evidence": evidence,
        }
        wire["steps"] = [step, child]
        with pytest.raises(ValidationError, match="fallback provider child"):
            LogTracePayload.model_validate({"terminal_trace": wire})

        child.pop("guidance_evidence")
        payload = LogTracePayload.model_validate({"terminal_trace": wire})
        assert payload.terminal_trace is not None
        assert payload.terminal_trace.steps[1].guidance_evidence is None

    def test_rejects_partial_plan_correlation(self) -> None:
        wire = self._wire()
        wire["plan_id"] = "plan-2"
        with pytest.raises(ValidationError, match="plan correlation"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_rejects_chronos_decision_from_a_different_graph_run(self) -> None:
        wire = self._wire()
        wire["control_evidence"] = {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 0,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": [],
            "invalid_contribution_refs": [],
            "fault_refs": [],
            "effect_receipt_refs": [],
            "effect_receipts": [],
            "graph_cycle_refs": [],
            "chronos_decisions": [
                {
                    "run_id": "33333333-3333-4333-8333-333333333333",
                    "sequence": 0,
                    "kind": "run_started",
                    "elapsed_ms": 0,
                    "deadline_ms": 1,
                }
            ],
        }
        with pytest.raises(ValidationError, match="RouterChronos decision run"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_rejects_raw_prompt_content(self):
        wire = self._wire()
        wire["raw_prompt"] = "never store me"
        with pytest.raises(ValidationError, match="raw_prompt"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    @pytest.mark.parametrize(
        "unsafe_preview",
        [
            "Patient Oleksii lives at 10 Main Street and has HIV.",
            "Call +380 67 123 45 67",
            "arbitrary free-form user content",
        ],
    )
    def test_rejects_free_form_user_prompt_preview(self, unsafe_preview: str) -> None:
        wire = self._wire()
        wire["prompt_evidence"] = [
            {
                "role": "user",
                "redacted_preview": unsafe_preview,
                "redaction_policy_version": "contextunity.prompt-redaction/v1",
            }
        ]

        with pytest.raises(ValidationError, match="closed redacted preview"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    @staticmethod
    def _control_evidence() -> dict[str, object]:
        receipt_id = "44444444-4444-4444-8444-444444444444"
        return {
            "node_attempts": 1,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 1,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": [],
            "invalid_contribution_refs": [],
            "fault_refs": [],
            "effect_receipt_refs": [receipt_id],
            "effect_receipts": [
                {
                    "receipt_id": receipt_id,
                    "operation_id": "55555555-5555-4555-8555-555555555555",
                    "idempotency_key": "66666666-6666-4666-8666-666666666666",
                    "effect_state": "committed",
                    "replay_safe": False,
                    "adapter_id": "federated:write",
                    "capability_id": "federated:write",
                    "effect_or_result_hash": "b" * 64,
                }
            ],
        }

    def test_accepts_closed_brain_read_control_evidence(self) -> None:
        wire = self._wire()
        control = self._control_evidence()
        fault_ref = "77777777-7777-4777-8777-777777777777"
        control["fault_refs"] = [fault_ref]
        control["brain_reads"] = [
            {
                "query_kind": "memory_read",
                "requested_depth": "deep",
                "effective_depth": "standard",
                "outcome": "executed",
                "degraded": True,
                "queue_wait_ms": 2,
                "duration_ms": 7,
                "retryable": True,
                "fault_ref": fault_ref,
            }
        ]
        wire["control_evidence"] = control

        payload = LogTracePayload.model_validate({"terminal_trace": wire})

        assert payload.terminal_trace.control_evidence is not None
        assert payload.terminal_trace.control_evidence.brain_reads[0].outcome == "executed"

    def test_rejects_brain_read_fault_outside_control_refs(self) -> None:
        wire = self._wire()
        control = self._control_evidence()
        control["brain_reads"] = [
            {
                "query_kind": "memory_read",
                "requested_depth": "deep",
                "effective_depth": "standard",
                "outcome": "queue_full",
                "degraded": False,
                "queue_wait_ms": 2,
                "duration_ms": 7,
                "retryable": True,
                "fault_ref": "77777777-7777-4777-8777-777777777777",
            }
        ]
        wire["control_evidence"] = control

        with pytest.raises(ValidationError, match="control fault_refs"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_accepts_closed_effect_receipt_control_evidence(self) -> None:
        wire = self._wire()
        wire["control_evidence"] = self._control_evidence()
        payload = LogTracePayload.model_validate({"terminal_trace": wire})
        assert payload.terminal_trace.control_evidence is not None
        assert payload.terminal_trace.control_evidence.tool_attempts == 1

    @pytest.mark.parametrize("mutation", ["missing_ref", "unsafe_replay", "failed_over_total"])
    def test_rejects_inconsistent_effect_control_evidence(self, mutation: str) -> None:
        wire = self._wire()
        control = self._control_evidence()
        if mutation == "missing_ref":
            control["effect_receipt_refs"] = []
        elif mutation == "unsafe_replay":
            receipts = control["effect_receipts"]
            assert isinstance(receipts, list)
            receipt = receipts[0]
            assert isinstance(receipt, dict)
            receipt["replay_safe"] = True
        else:
            control["failed_tool_attempts"] = 2
        wire["control_evidence"] = control
        with pytest.raises(ValidationError):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_rejects_nested_tool_payload(self):
        wire = self._wire()
        wire["steps"] = [
            {
                "sequence": 0,
                "attempt_id": "33333333-3333-4333-8333-333333333333",
                "kind": "tool",
                "name": "search",
                "status": "succeeded",
                "duration_ms": 1,
                "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                "tool_payload": {"secret": "value"},
            }
        ]
        with pytest.raises(ValidationError, match="tool_payload"):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_rejects_legacy_open_fields_alongside_terminal_trace(self):
        with pytest.raises(ValidationError, match="legacy open-content"):
            LogTracePayload.model_validate(
                {"terminal_trace": self._wire(), "metadata": {"raw_response": "value"}}
            )

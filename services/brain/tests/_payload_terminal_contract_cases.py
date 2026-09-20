"""Canonical execution-trace v1 payload contract cases."""

from __future__ import annotations

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, json_dict_list_as_json
from contextunity.core.sdk.agentic_guidance import (
    AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
    trusted_agentic_guidance_artifact_v1,
)
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from services.brain.tests._payload_terminal_fixtures import (
    empty_control_evidence,
    terminal_trace_wire,
)

from contextunity.brain.payloads import LogTracePayload
from contextunity.brain.payloads.memory import TerminalExecutionTracePayload

_GUIDANCE_ARTIFACT_VERSION, _GUIDANCE_CONTENT_DIGEST = trusted_agentic_guidance_artifact_v1(
    "2026.07.1"
)


class TerminalContractCases:
    """Observable contracts for the sole accepted terminal trace wire shape."""

    @staticmethod
    def _wire() -> JsonDict:
        return terminal_trace_wire()

    @staticmethod
    def _terminal(wire: JsonDict) -> TerminalExecutionTracePayload:
        terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace
        assert terminal is not None
        return terminal

    def test_accepts_exact_v1_terminal_payload(self) -> None:
        terminal = self._terminal(self._wire())

        assert terminal.schema_version == "contextunity.execution-trace/v1"
        assert terminal.terminal_reason == "verified_success"

    def test_rejects_bare_or_noncanonical_trace_payloads(self) -> None:
        wire = self._wire()
        with pytest.raises(ValidationError):
            LogTracePayload.model_validate(wire)
        for schema_version in (
            "LogTrace",
            "contextunity.execution-trace/v2",
            "contextunity.execution-trace/v8",
        ):
            candidate = self._wire()
            candidate["schema_version"] = schema_version
            with pytest.raises(ValidationError):
                LogTracePayload.model_validate({"terminal_trace": candidate})

    def test_requires_source_scope_control_evidence_and_current_reasons(self) -> None:
        wire = self._wire()
        wire.pop("source_scope_path")
        with pytest.raises(ValidationError):
            self._terminal(wire)

        wire = self._wire()
        wire.pop("control_evidence")
        with pytest.raises(ValidationError):
            self._terminal(wire)

        for reason in ("completed", "execution_error", "security_rejected"):
            wire = self._wire()
            wire["terminal_reason"] = reason
            with pytest.raises(ValidationError):
                self._terminal(wire)

    def test_accepts_closed_guidance_evidence_and_rejects_raw_content(self) -> None:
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
        assert terminal.steps[0].guidance_evidence is not None

        guidance = as_json_dict(as_json_dict_list(wire["steps"])[0]["guidance_evidence"])
        guidance["content"] = "RAW_GUIDANCE_SENTINEL_must_never_persist"
        with pytest.raises(ValidationError):
            LogTracePayload.model_validate({"terminal_trace": wire})

    def test_accepts_matching_artifact_ref_and_rejects_raw_or_mismatched_reference(self) -> None:
        wire = self._wire()
        attempt_id = "33333333-3333-4333-8333-333333333333"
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
                        "policy_digest": AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
                        "descriptor": {
                            "artifact_id": "core.agentic-ethos",
                            "artifact_version": _GUIDANCE_ARTIFACT_VERSION,
                            "content_digest": _GUIDANCE_CONTENT_DIGEST,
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
        assert self._terminal(wire).steps[0].artifact_ref is not None

        step = as_json_dict_list(wire["steps"])[0]
        artifact_ref = as_json_dict(step["artifact_ref"])
        artifact_ref["content"] = "RAW_MODEL_CONTENT_must_not_enter_trace"
        with pytest.raises(ValidationError):
            self._terminal(wire)
        artifact_ref.pop("content")
        as_json_dict(artifact_ref["identity"])["tenant_id"] = "tenant-b"
        with pytest.raises(ValidationError):
            self._terminal(wire)

    def test_accepts_closed_control_and_replan_evidence(self) -> None:
        wire = self._wire()
        wire.update(
            {
                "plan_id": "plan-1",
                "plan_revision": 1,
                "terminal_status": "failed",
                "terminal_reason": "replan_requested",
                "control_evidence": empty_control_evidence(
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
        assert self._terminal(wire).terminal_reason == "replan_requested"

        wire.pop("control_evidence")
        with pytest.raises(ValidationError):
            self._terminal(wire)

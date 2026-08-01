"""Terminal trace payload contract cases."""

from __future__ import annotations

from copy import deepcopy

import pytest
from pydantic import ValidationError

from contextunity.brain.payloads import (
    LogTracePayload,
)


class TerminalUsageCases:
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

    def test_provider_usage_details_are_validated_and_preserved_per_model_attempt(self) -> None:
        wire = self._wire()
        guidance = {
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
        wire["steps"] = [
            {
                "sequence": 0,
                "attempt_id": "33333333-3333-4333-8333-333333333333",
                "kind": "model",
                "name": "test/model",
                "status": "succeeded",
                "duration_ms": 1,
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 3,
                    "cost_micros": 2,
                    "provider_details": {
                        "schema_id": "openai.responses.usage/v1",
                        "values": {
                            "openai.cached_input_tokens": 7,
                            "openai.reasoning_output_tokens": 2,
                        },
                    },
                },
                "guidance_evidence": guidance,
            }
        ]
        wire["usage"] = {"input_tokens": 10, "output_tokens": 3, "cost_micros": 2}

        payload = LogTracePayload.model_validate({"terminal_trace": wire})

        terminal = payload.terminal_trace
        assert terminal is not None
        details = terminal.steps[0].usage.provider_details
        assert details is not None
        assert details.values["openai.cached_input_tokens"] == 7

        wire_encoded = deepcopy(wire)
        encoded_step = wire_encoded["steps"][0]
        encoded_step["usage"]["provider_details"]["values"] = {
            "openai.cached_input_tokens": "7",
            "openai.reasoning_output_tokens": "2",
        }
        encoded = LogTracePayload.model_validate({"terminal_trace": wire_encoded})
        assert encoded.terminal_trace is not None
        assert encoded.terminal_trace.steps[0].usage.provider_details is not None
        assert encoded.terminal_trace.steps[0].usage.provider_details.values == {
            "openai.cached_input_tokens": 7,
            "openai.reasoning_output_tokens": 2,
        }

        float_wire = deepcopy(wire)
        float_step = float_wire["steps"][0]
        float_step["usage"]["provider_details"]["values"] = {
            "openai.cached_input_tokens": 7.0,
        }
        with pytest.raises(ValidationError):
            LogTracePayload.model_validate({"terminal_trace": float_wire})

        invalid = self._wire()
        invalid["steps"] = list(wire["steps"])
        invalid["usage"] = wire["usage"]
        invalid_step = invalid["steps"][0]
        assert isinstance(invalid_step, dict)
        invalid_usage = invalid_step["usage"]
        assert isinstance(invalid_usage, dict)
        invalid_details = invalid_usage["provider_details"]
        assert isinstance(invalid_details, dict)
        invalid_details["schema_id"] = "unknown.usage/v1"
        with pytest.raises(ValidationError, match="unknown provider usage schema"):
            LogTracePayload.model_validate({"terminal_trace": invalid})

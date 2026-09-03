"""Terminal trace payload contract cases."""

from __future__ import annotations

from copy import deepcopy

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


class TerminalUsageCases:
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

    def test_provider_usage_details_are_validated_and_preserved_per_model_attempt(self) -> None:
        wire = self._wire()
        guidance: JsonDict = {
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
        wire["steps"] = json_dict_list_as_json(
            [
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
        )
        wire["usage"] = {"input_tokens": 10, "output_tokens": 3, "cost_micros": 2}

        payload = LogTracePayload.model_validate({"terminal_trace": wire})

        terminal = payload.terminal_trace
        assert terminal is not None
        details = terminal.steps[0].usage.provider_details
        assert details is not None
        assert details.values["openai.cached_input_tokens"] == 7

        wire_encoded = deepcopy(wire)
        encoded_step = as_json_dict_list(wire_encoded["steps"])[0]
        encoded_usage = as_json_dict(encoded_step["usage"])
        encoded_details = as_json_dict(encoded_usage["provider_details"])
        encoded_details["values"] = {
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
        float_step = as_json_dict_list(float_wire["steps"])[0]
        float_usage = as_json_dict(float_step["usage"])
        float_details = as_json_dict(float_usage["provider_details"])
        float_details["values"] = {
            "openai.cached_input_tokens": 7.0,
        }
        with pytest.raises(ValidationError):
            LogTracePayload.model_validate({"terminal_trace": float_wire})

        invalid = self._wire()
        invalid["steps"] = list(wire["steps"])
        invalid["usage"] = wire["usage"]
        invalid_step = as_json_dict_list(invalid["steps"])[0]
        invalid_usage = as_json_dict(invalid_step["usage"])
        invalid_details = as_json_dict(invalid_usage["provider_details"])
        invalid_details["schema_id"] = "unknown.usage/v1"
        with pytest.raises(ValidationError, match="unknown provider usage schema"):
            LogTracePayload.model_validate({"terminal_trace": invalid})

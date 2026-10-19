"""Structured-output LLM fallback for typed classification requests."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from contextunity.core.types import WireValue
from pydantic import ValidationError

from ..types import (
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    TextPart,
)

_OUTPUT_INSTRUCTIONS = """Classify the subject against only the supplied option IDs.
Return exactly one JSON object with these fields:
status (selected, no_match, or uncertain),
selected_option_id (one supplied ID only for selected, otherwise null),
reason_code (selected, no_match, uncertain, or invalid_candidate_id),
confidence (number from 0 to 1 or null), and margin (number from 0 to 1 or null).
Use no_match when no supplied option matches. Use uncertain when the evidence is insufficient."""


def build_classification_model_request(
    request: ClassificationRequest,
    *,
    provider_config: Mapping[str, WireValue] | None = None,
) -> ModelRequest:
    """Encode the canonical classification request for a JSON-object LLM response."""
    system_instructions = _OUTPUT_INSTRUCTIONS
    if request.instructions is not None:
        system_instructions = f"{system_instructions}\n\n{request.instructions}"
    return ModelRequest(
        system=system_instructions,
        parts=[TextPart(text=request.model_dump_json(exclude={"instructions"}))],
        response_format="json_object",
        provider_config=dict(provider_config) if provider_config is not None else {},
    )


def parse_classification_model_response(response: ModelResponse) -> ClassificationResult:
    """Validate an LLM JSON response against the shared classification result schema."""
    try:
        return ClassificationResult.model_validate_json(response.text)
    except (ValidationError, ValueError) as exc:
        raise ModelResponseFormatError(
            "Structured classification response violates the result contract",
            provider_info=response.raw_provider,
        ) from exc


__all__ = ["build_classification_model_request", "parse_classification_model_response"]

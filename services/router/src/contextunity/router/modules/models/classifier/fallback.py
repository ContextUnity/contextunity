"""Structured-output LLM fallback for typed classification requests."""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, override

from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from contextunity.core.types import WireValue
from pydantic import ValidationError

from ..base import BaseClassifier, BaseLLM
from ..types import (
    ModelCapability,
    ModelCapabilityError,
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


class StructuredOutputLLMClassifier(BaseClassifier):
    """Adapt one Router LLM to the shared classification result contract.

    ``ModelInvocationGateway`` can route the generated request through its
    regular LLM accounting path and parse the response with this adapter.
    """

    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset()

    def __init__(self, model: BaseLLM) -> None:
        """Wrap an LLM that declares structured-output capability."""
        capabilities = self._capabilities_for(model)
        if ModelCapability.STRUCTURED_OUTPUT not in capabilities:
            raise ModelCapabilityError(
                "Wrapped LLM does not declare structured-output capability",
                provider_info=model.provider_info,
            )
        self._model = model
        super().__init__(
            provider=model.provider_info.provider,
            model_name=model.provider_info.model_name,
        )
        object.__setattr__(self, "model_capabilities", capabilities)

    @staticmethod
    def _capabilities_for(model: BaseLLM) -> frozenset[ModelCapability]:
        """Expose classification only when the wrapped model declares structured output."""
        if ModelCapability.STRUCTURED_OUTPUT not in model.model_capabilities:
            return frozenset()
        return frozenset({ModelCapability.CLASSIFICATION, ModelCapability.STRUCTURED_OUTPUT})

    @property
    def model(self) -> BaseLLM:
        """Return the Router-resolved LLM used for structured fallback."""
        return self._model

    @staticmethod
    def build_model_request(
        request: ClassificationRequest,
        *,
        provider_config: Mapping[str, WireValue] | None = None,
    ) -> ModelRequest:
        """Encode the canonical request for a JSON-object LLM response."""
        system_instructions = _OUTPUT_INSTRUCTIONS
        if request.instructions is not None:
            system_instructions = f"{system_instructions}\n\n{request.instructions}"
        return ModelRequest(
            system=system_instructions,
            parts=[TextPart(text=request.model_dump_json(exclude={"instructions"}))],
            response_format="json_object",
            provider_config=dict(provider_config) if provider_config is not None else {},
        )

    @staticmethod
    def parse_model_response(
        response: ModelResponse,
    ) -> ClassificationResult:
        """Validate an LLM JSON response against the shared result schema."""
        try:
            return ClassificationResult.model_validate_json(response.text)
        except (ValidationError, ValueError) as exc:
            raise ModelResponseFormatError(
                "Structured classification response violates the result contract",
                provider_info=response.raw_provider,
            ) from exc

    @override
    async def _classify(
        self,
        request: ClassificationRequest,
    ) -> ClassificationResult:
        """Reject direct execution so the gateway owns provider invocation."""
        _ = request
        raise ModelCapabilityError(
            "Structured-output classifier must be invoked through ModelInvocationGateway",
            provider_info=self._model.provider_info,
        )


__all__ = ["StructuredOutputLLMClassifier"]

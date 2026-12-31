"""Protocol-faithful model fakes and provider payloads for Router model unit suites."""

from __future__ import annotations

from collections.abc import AsyncIterator

from contextunity.core.types import JsonDict

from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
)


class StubLLM(BaseLLM):
    """Provide the abstract LLM surface; suites override only what they exercise."""

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        raise NotImplementedError

    def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request

        async def events() -> AsyncIterator[ModelStreamEvent]:
            yield FinalTextEvent(text="unused")

        return events()


def classification_response(
    provider: str,
    *,
    probabilities: dict[str, float],
    confidence: float,
    input_tokens: int,
    output_tokens: int,
) -> JsonDict:
    """Return the ``openai``, ``subq`` or ``jev`` decision payload choosing the likeliest option."""
    choice = max(probabilities, key=lambda option: probabilities[option])
    usage: JsonDict = {"input_tokens": input_tokens, "output_tokens": output_tokens}
    if provider == "openai":
        return {
            "model": "gpt-6-luna",
            "answers": [
                {
                    "type": "choice",
                    "name": "classification",
                    "choice": choice,
                    "probabilities": [
                        {"value": value, "probability": probability}
                        for value, probability in probabilities.items()
                    ],
                    "confidence": confidence,
                }
            ],
            "usage": usage,
        }
    return {
        "model": {"subq": "subq-snap-preview", "jev": "jev-1.13.0"}[provider],
        "answers": {
            "classification": {
                "type": "choice",
                "choice": choice,
                "probabilities": {**probabilities},
                "confidence": confidence,
            }
        },
        "usage": usage,
    }

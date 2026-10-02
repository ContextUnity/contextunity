"""Typed adapter for TypeSafe AI System One classification."""

from __future__ import annotations

import json
import math
from collections.abc import AsyncIterator
from typing import ClassVar, override

import httpx
from contextunity.core.classification import (
    JevClassificationRequest,
    JevClassificationResult,
    validate_jev_classification_result,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_json_dict
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import SYSTEM_ONE_INPUT_PRICE_MICROS_PER_MILLION

from ..base import BaseLLM
from ..registry import model_registry
from ..types import (
    FinalTextEvent,
    ModelCapabilities,
    ModelError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponse,
    ModelResponseFormatError,
    ModelStreamEvent,
    ModelTimeoutError,
    ProviderInfo,
    UsageEvent,
    UsageStats,
)
from .jev_admission import MAX_JEV_INPUT_TOKENS, PINNED_JEV_MODEL, require_jev_admission

SYSTEM_ONE_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
_NO_MATCH_OPTION = "__no_match__"
_QUESTION_ID = "classification"


class _ClassificationEnvelope(BaseModel):
    """Bounded node instructions and the shared classification request."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", frozen=True, strict=True, hide_input_in_errors=True
    )

    instructions: str = Field(min_length=1, max_length=2_048)
    request: JevClassificationRequest


@model_registry.register_llm("jevai", "*")
class JevAILLM(BaseLLM):
    """Send a closed option classification request to TypeSafe System One.

    The provider accepts a JSON ``_ClassificationEnvelope`` in a model request
    and returns a validated ``JevClassificationResult`` as JSON. It performs
    one bounded HTTPS request to the fixed System One endpoint. Missing
    credentials, transport failures, oversized replies, and invalid choices
    raise a typed model error; no candidate ID is synthesized.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    def __init__(
        self,
        config: RouterConfig,
        model_name: str | None = None,
        **kwargs: object,
    ) -> None:
        """Resolve the Router-owned model and credential configuration."""
        api_key_arg = kwargs.pop("api_key", None)
        if kwargs:
            raise ConfigurationError(
                "Unsupported Jev provider constructor options",
                provider="jevai",
                invalid_kwargs=sorted(kwargs),
            )
        provider_config = config.jevai
        selected_model = (model_name or provider_config.model_name).strip()
        if selected_model not in provider_config.allowed_models:
            raise ConfigurationError(
                "Jev model is not allowlisted by Router configuration", provider="jevai"
            )
        super().__init__(provider="jevai", model_name=selected_model)
        self._provider_config = provider_config
        self._api_key = (
            api_key_arg if isinstance(api_key_arg, str) and api_key_arg else provider_config.api_key
        )
        self._capabilities = ModelCapabilities(supports_text=True)

    @property
    @override
    def capabilities(self) -> ModelCapabilities:
        """Declare the JSON-text transport used by Router's typed invocation gateway."""
        return self._capabilities

    @override
    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Invoke System One and return a closed, validated classification result."""
        if not self._api_key:
            raise ModelError(
                "Jev provider credentials are unavailable",
                provider_info=self._jev_provider_info(),
                code="JEV_PROVIDER_UNAVAILABLE",
            )
        envelope = self._parse_envelope(request)
        payload = self._system_one_payload(envelope)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > self._provider_config.max_request_bytes:
            raise ModelResponseFormatError(
                "Jev request exceeds the Router byte limit", provider_info=self._jev_provider_info()
            )

        require_jev_admission(self._model_name)
        try:
            response_body = await self._post(body)
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(
                "Jev System One request timed out", provider_info=self._jev_provider_info()
            ) from exc
        except httpx.RequestError as exc:
            raise ModelError(
                "Jev System One transport failed",
                provider_info=self._jev_provider_info(),
                code="JEV_TRANSPORT_ERROR",
            ) from exc

        result, usage = self._parse_response(response_body, envelope)
        return ModelResponse(
            text=result.model_dump_json(),
            usage=usage,
            raw_provider=self._jev_provider_info(),
        )

    @override
    def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        """Yield the complete typed result as one non-streaming provider event."""

        async def _events() -> AsyncIterator[ModelStreamEvent]:
            response = await self._generate(request)
            if response.usage is not None:
                yield UsageEvent(usage=response.usage)
            yield FinalTextEvent(text=response.text)

        return _events()

    def _jev_provider_info(self) -> ProviderInfo:
        return ProviderInfo(
            provider="jevai",
            model_name=self._model_name,
            model_key=f"jevai/{self._model_name}",
        )

    @staticmethod
    def _parse_envelope(request: ModelRequest) -> _ClassificationEnvelope:
        prompt = request.to_text_prompt()
        try:
            raw: object = json.loads(prompt)
            return _ClassificationEnvelope.model_validate(raw)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise ModelResponseFormatError(
                "Jev input does not satisfy the typed classification envelope"
            ) from exc

    def _system_one_payload(self, envelope: _ClassificationEnvelope) -> dict[str, object]:
        criteria = {option.option_id: option.description for option in envelope.request.options}
        criteria[_NO_MATCH_OPTION] = "None of the authorized options matches the subject."
        instructions = (
            f"{envelope.instructions}\nChoose only a supplied option ID, or {_NO_MATCH_OPTION}."
        )
        return {
            "model": self._model_name,
            "state": {"subject": envelope.request.subject},
            "questions": {
                _QUESTION_ID: {
                    "type": "choice",
                    "instructions": instructions,
                    "criteria": criteria,
                }
            },
        }

    async def _post(self, body: bytes) -> bytes:
        async with httpx.AsyncClient(
            timeout=self._provider_config.timeout_sec,
            follow_redirects=False,
        ) as client:
            async with client.stream(
                "POST",
                SYSTEM_ONE_ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                content=body,
            ) as response:
                if response.status_code in {429, 529}:
                    raise ModelRateLimitError(
                        "Jev System One rate limit reached", provider_info=self._jev_provider_info()
                    )
                if response.status_code in {401, 403}:
                    raise ModelError(
                        "Jev System One rejected Router credentials",
                        provider_info=self._jev_provider_info(),
                        code="JEV_AUTH_ERROR",
                    )
                if response.is_error:
                    raise ModelError(
                        "Jev System One rejected the classification request",
                        provider_info=self._jev_provider_info(),
                        code="JEV_UPSTREAM_ERROR",
                    )
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(content) + len(chunk) > self._provider_config.max_response_bytes:
                        raise ModelResponseFormatError(
                            "Jev response exceeds the Router byte limit",
                            provider_info=self._jev_provider_info(),
                        )
                    content.extend(chunk)
                return bytes(content)

    def _parse_response(
        self,
        body: bytes,
        envelope: _ClassificationEnvelope,
    ) -> tuple[JevClassificationResult, UsageStats]:
        try:
            raw: object = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelResponseFormatError(
                "Jev System One returned invalid JSON", provider_info=self._jev_provider_info()
            ) from exc
        if not is_json_dict(raw):
            raise ModelResponseFormatError(
                "Jev System One response must be an object", provider_info=self._jev_provider_info()
            )
        answers = raw.get("answers")
        if not is_json_dict(answers):
            raise ModelResponseFormatError(
                "Jev System One response omitted the choice answer",
                provider_info=self._jev_provider_info(),
            )
        answer = answers.get(_QUESTION_ID)
        if not is_json_dict(answer):
            raise ModelResponseFormatError(
                "Jev System One response omitted the choice answer",
                provider_info=self._jev_provider_info(),
            )
        if answer.get("type") != "choice":
            raise ModelResponseFormatError(
                "Jev System One returned a non-choice answer",
                provider_info=self._jev_provider_info(),
            )

        choice = answer.get("choice")
        probabilities = answer.get("probabilities")
        confidence = _probability(answer.get("confidence"))
        allowed_ids = {option.option_id for option in envelope.request.options}
        allowed_ids.add(_NO_MATCH_OPTION)
        if not isinstance(choice, str) or choice not in allowed_ids:
            raise ModelResponseFormatError(
                "Jev System One selected outside the closed option space",
                provider_info=self._jev_provider_info(),
            )
        if not is_json_dict(probabilities) or set(probabilities) != allowed_ids:
            raise ModelResponseFormatError(
                "Jev System One probabilities do not match the closed option space",
                provider_info=self._jev_provider_info(),
            )
        parsed_probabilities: dict[str, float] = {
            option_id: _probability(value) for option_id, value in probabilities.items()
        }
        sorted_probabilities = sorted(parsed_probabilities.values(), reverse=True)
        if not sorted_probabilities or not math.isclose(
            sum(sorted_probabilities), 1.0, abs_tol=0.02
        ):
            raise ModelResponseFormatError(
                "Jev System One probabilities are not a normalized distribution",
                provider_info=self._jev_provider_info(),
            )
        if parsed_probabilities[choice] != sorted_probabilities[0]:
            raise ModelResponseFormatError(
                "Jev System One answer does not match its highest probability",
                provider_info=self._jev_provider_info(),
            )
        margin = round(
            sorted_probabilities[0]
            - (sorted_probabilities[1] if len(sorted_probabilities) > 1 else 0.0),
            6,
        )
        status = "no_match" if choice == _NO_MATCH_OPTION else "selected"
        result = JevClassificationResult(
            status=status,
            selected_option_id=None if status == "no_match" else choice,
            reason_code=status,
            confidence=confidence,
            margin=margin,
        )
        try:
            validate_jev_classification_result(result, envelope.request)
        except ValueError as exc:
            raise ModelResponseFormatError(
                "Jev System One result failed answer-space validation",
                provider_info=self._jev_provider_info(),
            ) from exc
        if raw.get("model") != PINNED_JEV_MODEL:
            raise ModelResponseFormatError(
                "Jev System One resolved an unpriced model version",
                provider_info=self._jev_provider_info(),
            )
        usage = _usage(raw.get("usage"))
        if usage.input_tokens is None or usage.input_tokens > MAX_JEV_INPUT_TOKENS:
            raise ModelResponseFormatError(
                "Jev System One usage exceeds the priced request limit",
                provider_info=self._jev_provider_info(),
            )
        input_cost_micros = (
            usage.input_tokens * SYSTEM_ONE_INPUT_PRICE_MICROS_PER_MILLION + 999_999
        ) // 1_000_000
        input_cost = input_cost_micros / 1_000_000
        return result, usage.model_copy(
            update={
                "input_cost": input_cost,
                "output_cost": 0.0,
                "total_cost": input_cost,
            }
        )


def _probability(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ModelResponseFormatError("Jev probability is not numeric")
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0.0 or parsed > 1.0:
        raise ModelResponseFormatError("Jev probability is outside [0, 1]")
    return parsed


def _usage(value: object) -> UsageStats:
    if not is_json_dict(value):
        raise ModelResponseFormatError("Jev usage is missing or malformed")
    input_tokens = _token_count(value.get("input_tokens"))
    output_tokens = _token_count(value.get("output_tokens"))
    if input_tokens is None or output_tokens is None:
        raise ModelResponseFormatError("Jev usage token counts are missing or malformed")
    total_tokens = input_tokens + output_tokens
    if "total_tokens" in value:
        reported_total = _token_count(value.get("total_tokens"))
        if reported_total is None:
            raise ModelResponseFormatError("Jev usage total is malformed")
        if reported_total != total_tokens:
            raise ModelResponseFormatError("Jev usage token totals are inconsistent")
        total_tokens = reported_total
    return UsageStats(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
    )


def _token_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


__all__ = ["JevAILLM", "SYSTEM_ONE_ENDPOINT"]

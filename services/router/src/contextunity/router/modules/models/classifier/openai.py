"""Native OpenAI Decisions API classifier adapter."""

from __future__ import annotations

import json
import math
from typing import ClassVar, override

import httpx
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
    validate_classification_result,
)
from contextunity.core.types import is_json_dict, is_object_list

from contextunity.router.core import RouterConfig

from ..base import BaseClassifier
from ..types import (
    ClassifierResponse,
    ModelCapability,
    ModelError,
    ModelRateLimitError,
    ModelResponseFormatError,
    ModelTimeoutError,
    ProviderInfo,
    UsageStats,
)

DECISIONS_ENDPOINT = "https://api.openai.com/v1/decisions"
DEFAULT_DECISIONS_MODEL_NAME = "gpt-6-luna"
MAX_REQUEST_BYTES = 65_536
MAX_RESPONSE_BYTES = 65_536
_NO_MATCH_OPTION = "__no_match__"
_QUESTION_ID = "classification"
_REDACTED_AUTHORIZATION = "Bearer [REDACTED:Bearer token]"


class OpenAIDecisionClassifier(BaseClassifier):
    """Classify authorized options with OpenAI's non-autoregressive Decisions API.

    The adapter sends a provider-native choice question to the fixed Decisions
    endpoint using Router-owned OpenAI credentials. Invalid answers, transport
    failures, and oversized messages raise typed model errors.
    """

    model_capabilities: ClassVar[frozenset[ModelCapability]] = frozenset(
        {ModelCapability.CLASSIFICATION}
    )

    def __init__(
        self,
        config: RouterConfig,
        model_name: str | None = None,
        *,
        api_key: str | None = None,
    ) -> None:
        """Resolve the Decisions model and Router-owned API key."""
        selected_model = (model_name or DEFAULT_DECISIONS_MODEL_NAME).strip()
        if not selected_model:
            raise ConfigurationError("OpenAI Decisions model name is empty", provider="openai")
        super().__init__(provider="openai", model_name=selected_model)
        self._api_key = api_key if api_key is not None else config.openai.api_key

    @property
    def budget_model_key(self) -> str:
        """Use the Decisions endpoint price independently from generic text output."""
        return f"openai/decisions/{self._model_name}"

    @override
    async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
        """Call the Decisions API and validate its choice against the request."""
        return (await self._classify_with_usage(request)).result

    @override
    async def _classify_with_usage(self, request: ClassificationRequest) -> ClassifierResponse:
        """Call the Decisions API and preserve its token counts for Router accounting."""
        if not self._api_key:
            raise ModelError(
                "OpenAI credentials unavailable",
                provider_info=self._provider_info,
                code="OPENAI_CREDENTIALS_UNAVAILABLE",
            )
        body = self._encode_request(request)
        if len(body) > MAX_REQUEST_BYTES:
            raise ModelResponseFormatError(
                "OpenAI Decisions request exceeds the Router byte limit",
                provider_info=self._provider_info,
            )

        try:
            response_body = await self._post(body)
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(
                "OpenAI Decisions request timed out", provider_info=self._provider_info
            ) from exc
        except httpx.RequestError as exc:
            raise ModelError(
                "OpenAI Decisions transport failed",
                provider_info=self._provider_info,
                code="OPENAI_DECISIONS_TRANSPORT_ERROR",
            ) from exc
        return self._parse_response(response_body, request)

    def _encode_request(self, request: ClassificationRequest) -> bytes:
        """Build the Decisions API input and closed choice space."""
        input_lines = [f"Subject: {request.subject}"]
        if request.context is not None:
            input_lines.append(f"Context: {request.context}")
        choices = [
            {"value": option.option_id, "description": option.description}
            for option in request.options
        ]
        choices.append(
            {
                "value": _NO_MATCH_OPTION,
                "description": "None of the authorized options matches the subject.",
            }
        )
        payload: dict[str, object] = {
            "model": self._model_name,
            "input": "\n\n".join(input_lines),
            "questions": [
                {
                    "type": "choice",
                    "name": _QUESTION_ID,
                    "instructions": "\n".join(
                        part
                        for part in (
                            request.instructions,
                            "Choose the matching authorized option or __no_match__.",
                        )
                        if part is not None
                    ),
                    "choices": choices,
                }
            ],
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    async def _post(self, body: bytes) -> bytes:
        """Send one bounded HTTPS request without following redirects."""
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            try:
                async with client.stream(
                    "POST",
                    DECISIONS_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    content=body,
                ) as response:
                    try:
                        if response.status_code == 429:
                            raise ModelRateLimitError(
                                "OpenAI Decisions rate limit reached",
                                provider_info=self._provider_info,
                            )
                        if response.status_code in {401, 403}:
                            raise ModelError(
                                "OpenAI Decisions rejected Router credentials",
                                provider_info=self._provider_info,
                                code="OPENAI_AUTH_ERROR",
                            )
                        if 500 <= response.status_code < 600:
                            response.raise_for_status()
                        if response.is_error:
                            raise ModelError(
                                "OpenAI Decisions rejected the classification request",
                                provider_info=self._provider_info,
                                code="OPENAI_DECISIONS_UPSTREAM_ERROR",
                            )
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                                raise ModelResponseFormatError(
                                    "OpenAI Decisions response exceeds the Router byte limit",
                                    provider_info=self._provider_info,
                                )
                            content.extend(chunk)
                        return bytes(content)
                    finally:
                        response.request.headers["Authorization"] = _REDACTED_AUTHORIZATION
            except httpx.RequestError as exc:
                exc.request.headers["Authorization"] = _REDACTED_AUTHORIZATION
                raise

    def _parse_response(
        self,
        body: bytes,
        request: ClassificationRequest,
    ) -> ClassifierResponse:
        """Parse one provider choice, token usage, and answer distribution."""
        try:
            raw: object = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelResponseFormatError(
                "OpenAI Decisions returned invalid JSON", provider_info=self._provider_info
            ) from exc
        if not is_json_dict(raw):
            raise ModelResponseFormatError(
                "OpenAI Decisions response must be an object", provider_info=self._provider_info
            )
        if raw.get("model") != self._model_name:
            raise ModelResponseFormatError(
                "OpenAI Decisions returned a different model version",
                provider_info=self._provider_info,
            )
        answers = raw.get("answers")
        if not is_object_list(answers) or len(answers) != 1 or not is_json_dict(answers[0]):
            raise ModelResponseFormatError(
                "OpenAI Decisions response must contain one classification answer",
                provider_info=self._provider_info,
            )
        answer = answers[0]
        if answer.get("name") != _QUESTION_ID or answer.get("type") != "choice":
            raise ModelResponseFormatError(
                "OpenAI Decisions returned an unexpected answer type",
                provider_info=self._provider_info,
            )

        choice = answer.get("choice")
        confidence = _probability(answer.get("confidence"), self._provider_info)
        probabilities = answer.get("probabilities")
        allowed_ids = {option.option_id for option in request.options} | {_NO_MATCH_OPTION}
        if not isinstance(choice, str) or choice not in allowed_ids:
            raise ModelResponseFormatError(
                "OpenAI Decisions selected outside the closed option space",
                provider_info=self._provider_info,
            )
        if not is_object_list(probabilities):
            raise ModelResponseFormatError(
                "OpenAI Decisions omitted choice probabilities", provider_info=self._provider_info
            )
        parsed: dict[str, float] = {}
        for item in probabilities:
            if not is_json_dict(item):
                raise ModelResponseFormatError(
                    "OpenAI Decisions returned invalid choice probabilities",
                    provider_info=self._provider_info,
                )
            value = item.get("value")
            if not isinstance(value, str) or value in parsed:
                raise ModelResponseFormatError(
                    "OpenAI Decisions returned invalid choice probabilities",
                    provider_info=self._provider_info,
                )
            parsed[value] = _probability(item.get("probability"), self._provider_info)
        if set(parsed) != allowed_ids:
            raise ModelResponseFormatError(
                "OpenAI Decisions probabilities do not match the closed option space",
                provider_info=self._provider_info,
            )
        ranked = sorted(parsed.values(), reverse=True)
        if not math.isclose(sum(ranked), 1.0, abs_tol=0.02):
            raise ModelResponseFormatError(
                "OpenAI Decisions probabilities are not normalized",
                provider_info=self._provider_info,
            )
        if parsed[choice] != ranked[0]:
            raise ModelResponseFormatError(
                "OpenAI Decisions answer does not match its highest probability",
                provider_info=self._provider_info,
            )

        status = "no_match" if choice == _NO_MATCH_OPTION else "selected"
        result = ClassificationResult(
            status=status,
            selected_option_id=None if status == "no_match" else choice,
            reason_code=status,
            confidence=confidence,
            margin=round(ranked[0] - (ranked[1] if len(ranked) > 1 else 0.0), 6),
        )
        try:
            validated_result = validate_classification_result(result, request)
        except ValueError as exc:
            raise ModelResponseFormatError(
                "OpenAI Decisions result failed answer-space validation",
                provider_info=self._provider_info,
            ) from exc
        usage = _usage(raw.get("usage"), self.budget_model_key, self._provider_info)
        return ClassifierResponse(result=validated_result, usage=usage)


def _usage(
    value: object,
    budget_model_key: str,
    provider_info: ProviderInfo,
) -> UsageStats:
    """Validate required Decisions usage and estimate endpoint-specific cost."""
    if value is None:
        raise ModelResponseFormatError(
            "OpenAI Decisions omitted required usage",
            provider_info=provider_info,
        )
    if not is_json_dict(value):
        raise ModelResponseFormatError(
            "OpenAI Decisions usage is malformed",
            provider_info=provider_info,
        )
    input_tokens = _token_count(value.get("input_tokens"))
    output_tokens = _token_count(value.get("output_tokens"))
    if input_tokens is None or output_tokens is None:
        raise ModelResponseFormatError(
            "OpenAI Decisions usage token counts are missing or malformed",
            provider_info=provider_info,
        )
    total_tokens = input_tokens + output_tokens
    if "total_tokens" in value:
        reported_total = _token_count(value.get("total_tokens"))
        if reported_total is None or reported_total != total_tokens:
            raise ModelResponseFormatError(
                "OpenAI Decisions usage total is inconsistent",
                provider_info=provider_info,
            )
    return UsageStats(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
    ).estimate_cost(budget_model_key)


def _token_count(value: object) -> int | None:
    """Return a non-negative provider token count."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _probability(value: object, provider_info: ProviderInfo) -> float:
    """Validate a finite provider probability."""
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ModelResponseFormatError(
            "OpenAI Decisions returned an invalid probability", provider_info=provider_info
        )
    probability = float(value)
    if not math.isfinite(probability) or probability < 0 or probability > 1:
        raise ModelResponseFormatError(
            "OpenAI Decisions returned an invalid probability", provider_info=provider_info
        )
    return probability


__all__ = ["OpenAIDecisionClassifier"]

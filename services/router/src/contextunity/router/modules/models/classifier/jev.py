"""Native TypeSafe System One classifier adapter."""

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
from contextunity.core.types import is_json_dict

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

SYSTEM_ONE_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
MAX_REQUEST_BYTES = 65_536
MAX_RESPONSE_BYTES = 65_536
_NO_MATCH_OPTION = "__no_match__"
_QUESTION_ID = "classification"
_REDACTED_AUTHORIZATION = "Bearer [REDACTED:Bearer token]"


class JevClassifier(BaseClassifier):
    """Classify a closed set of options through TypeSafe System One.

    The adapter sends the typed subject and candidate descriptions to the
    fixed provider endpoint using Router-owned TypeSafe credentials. Invalid
    answers, transport failures, and oversized messages raise typed model errors.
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
        """Resolve the TypeSafe model and Router-owned API key."""
        selected_model = (model_name or config.typesafe.default_model).strip()
        if not selected_model:
            raise ConfigurationError("TypeSafe model name is empty", provider="typesafe")
        super().__init__(provider="typesafe", model_name=selected_model)
        self._api_key = api_key if api_key is not None else config.typesafe.api_key

    @override
    async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
        """Call System One and validate its choice against the submitted options."""
        return (await self._classify_with_usage(request)).result

    @override
    async def _classify_with_usage(self, request: ClassificationRequest) -> ClassifierResponse:
        """Call System One and preserve its token counts for Router accounting."""
        if not self._api_key:
            raise ModelError(
                "TypeSafe credentials unavailable",
                provider_info=self._provider_info,
                code="TYPESAFE_CREDENTIALS_UNAVAILABLE",
            )
        body = self._encode_request(request)
        if len(body) > MAX_REQUEST_BYTES:
            raise ModelResponseFormatError(
                "Jev request exceeds the Router byte limit", provider_info=self._provider_info
            )

        try:
            response_body = await self._post(body)
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(
                "Jev System One request timed out", provider_info=self._provider_info
            ) from exc
        except httpx.RequestError as exc:
            raise ModelError(
                "Jev System One transport failed",
                provider_info=self._provider_info,
                code="JEV_TRANSPORT_ERROR",
            ) from exc
        return self._parse_response(response_body, request)

    def _encode_request(self, request: ClassificationRequest) -> bytes:
        """Build the provider-native choice question from authorized options."""
        criteria = {option.option_id: option.description for option in request.options}
        criteria[_NO_MATCH_OPTION] = "None of the authorized options matches the subject."
        state: dict[str, str] = {"subject": request.subject}
        if request.context is not None:
            state["context"] = request.context
        payload: dict[str, object] = {
            "model": self._model_name,
            "state": state,
            "questions": {
                _QUESTION_ID: {
                    "type": "choice",
                    "instructions": "\n".join(
                        part
                        for part in (
                            request.instructions,
                            f"Select the same item or {_NO_MATCH_OPTION}.",
                        )
                        if part is not None
                    ),
                    "criteria": criteria,
                }
            },
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    async def _post(self, body: bytes) -> bytes:
        """Send one bounded HTTPS request without following redirects."""
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            try:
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
                    try:
                        if response.status_code in {429, 529}:
                            raise ModelRateLimitError(
                                "Jev System One rate limit reached",
                                provider_info=self._provider_info,
                            )
                        if response.status_code in {401, 403}:
                            raise ModelError(
                                "Jev System One rejected Router credentials",
                                provider_info=self._provider_info,
                                code="JEV_AUTH_ERROR",
                            )
                        if 500 <= response.status_code < 600:
                            response.raise_for_status()
                        if response.is_error:
                            raise ModelError(
                                "Jev System One rejected the classification request",
                                provider_info=self._provider_info,
                                code="JEV_UPSTREAM_ERROR",
                            )
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                                raise ModelResponseFormatError(
                                    "Jev response exceeds the Router byte limit",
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
        """Parse one System One choice, usage record, and submitted answer space."""
        try:
            raw: object = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelResponseFormatError(
                "Jev System One returned invalid JSON", provider_info=self._provider_info
            ) from exc
        if not is_json_dict(raw):
            raise ModelResponseFormatError(
                "Jev System One response must be an object", provider_info=self._provider_info
            )
        resolved_model = raw.get("model")
        if not isinstance(resolved_model, str) or not resolved_model:
            raise ModelResponseFormatError(
                "TypeSafe response omitted its resolved model version",
                provider_info=self._provider_info,
            )
        answers = raw.get("answers")
        if not is_json_dict(answers):
            raise ModelResponseFormatError(
                "Jev System One response omitted the choice answer",
                provider_info=self._provider_info,
            )
        answer = answers.get(_QUESTION_ID)
        if not is_json_dict(answer) or answer.get("type") != "choice":
            raise ModelResponseFormatError(
                "Jev System One returned a non-choice answer", provider_info=self._provider_info
            )

        choice = answer.get("choice")
        probabilities = answer.get("probabilities")
        confidence = _probability(answer.get("confidence"), self._provider_info)
        allowed_ids = {option.option_id for option in request.options} | {_NO_MATCH_OPTION}
        if not isinstance(choice, str) or choice not in allowed_ids:
            raise ModelResponseFormatError(
                "Jev System One selected outside the closed option space",
                provider_info=self._provider_info,
            )
        if not is_json_dict(probabilities) or set(probabilities) != allowed_ids:
            raise ModelResponseFormatError(
                "Jev System One probabilities do not match the closed option space",
                provider_info=self._provider_info,
            )
        parsed = {
            option_id: _probability(value, self._provider_info)
            for option_id, value in probabilities.items()
        }
        ranked = sorted(parsed.values(), reverse=True)
        if not math.isclose(sum(ranked), 1.0, abs_tol=0.02):
            raise ModelResponseFormatError(
                "Jev System One probabilities are not normalized",
                provider_info=self._provider_info,
            )
        if parsed[choice] != ranked[0]:
            raise ModelResponseFormatError(
                "Jev System One answer does not match its highest probability",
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
                "Jev System One result failed answer-space validation",
                provider_info=self._provider_info,
            ) from exc
        usage = _usage(raw.get("usage"), self.budget_model_key, self._provider_info)
        return ClassifierResponse(result=validated_result, usage=usage)


def _usage(
    value: object,
    budget_model_key: str,
    provider_info: ProviderInfo,
) -> UsageStats:
    """Validate required TypeSafe usage and estimate its Router-owned cost."""
    if value is None:
        raise ModelResponseFormatError(
            "Jev System One omitted required usage",
            provider_info=provider_info,
        )
    if not is_json_dict(value):
        raise ModelResponseFormatError("Jev usage is malformed", provider_info=provider_info)
    input_tokens = _token_count(value.get("input_tokens"))
    output_tokens = _token_count(value.get("output_tokens"))
    if input_tokens is None or output_tokens is None:
        raise ModelResponseFormatError(
            "Jev usage token counts are missing or malformed",
            provider_info=provider_info,
        )
    total_tokens = input_tokens + output_tokens
    if "total_tokens" in value:
        reported_total = _token_count(value.get("total_tokens"))
        if reported_total is None or reported_total != total_tokens:
            raise ModelResponseFormatError(
                "Jev usage total is inconsistent",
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
            "Jev System One returned an invalid probability", provider_info=provider_info
        )
    probability = float(value)
    if not math.isfinite(probability) or probability < 0 or probability > 1:
        raise ModelResponseFormatError(
            "Jev System One returned an invalid probability", provider_info=provider_info
        )
    return probability


__all__ = ["JevClassifier"]

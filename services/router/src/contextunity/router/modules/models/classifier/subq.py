"""Native SubQ Decisions API classifier adapter."""

from __future__ import annotations

import json
import math
from typing import ClassVar, override
from urllib.parse import urlsplit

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
    ModelAuthenticationError,
    ModelCapability,
    ModelError,
    ModelRateLimitError,
    ModelResponseFormatError,
    ModelTimeoutError,
    ProviderInfo,
    UsageStats,
)

MAX_REQUEST_BYTES = 13 * 1_048_576
MAX_RESPONSE_BYTES = 65_536
SUBQ_MAX_CHOICE_CRITERIA = 255
_NO_MATCH_OPTION = "__no_match__"
_QUESTION_ID = "classification"
_REDACTED_AUTHORIZATION = "Bearer [REDACTED:Bearer token]"
_REQUEST_TIMEOUT_SECONDS = 8.0


class SubQClassifier(BaseClassifier):
    """Classify a bounded set of authorized text options with SubQ Snap.

    The adapter sends the SubQ Decisions API choice schema through the fixed
    ``systemone`` path, uses Router-owned credentials, and returns a closed
    classification result with provider token usage.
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
        max_choice_criteria: int | None = None,
    ) -> None:
        """Resolve the SubQ API settings and the per-invocation choice capacity."""
        subq_cfg = getattr(config, "subq", None)
        default_model = (
            getattr(subq_cfg, "default_model", "subq-snap-preview")
            if subq_cfg
            else "subq-snap-preview"
        )
        selected_model = (model_name or default_model).strip()
        if not selected_model:
            raise ConfigurationError("SubQ model name is empty", provider="subq")
        raw_base_url = (
            getattr(subq_cfg, "base_url", "https://api.subq.ai/v1")
            if subq_cfg
            else "https://api.subq.ai/v1"
        )
        base_url = raw_base_url.strip()
        try:
            parsed_base_url = urlsplit(base_url)
        except ValueError as exc:
            raise ConfigurationError("SubQ base URL is invalid", provider="subq") from exc
        if (
            not base_url
            or base_url != raw_base_url
            or parsed_base_url.scheme.lower() != "https"
            or not parsed_base_url.hostname
            or parsed_base_url.username is not None
            or parsed_base_url.password is not None
            or parsed_base_url.query
            or parsed_base_url.fragment
        ):
            raise ConfigurationError(
                "SubQ base URL must be an HTTPS URL without credentials, query, or fragment",
                provider="subq",
            )
        if max_choice_criteria is None:
            resolved_max_choice_criteria = None
        elif (
            isinstance(max_choice_criteria, bool)
            or max_choice_criteria < 1
            or max_choice_criteria > SUBQ_MAX_CHOICE_CRITERIA
        ):
            raise ConfigurationError(
                f"SubQ max_choice_criteria must be between 1 and {SUBQ_MAX_CHOICE_CRITERIA}",
                provider="subq",
            )
        else:
            resolved_max_choice_criteria = max_choice_criteria
        super().__init__(provider="subq", model_name=selected_model)
        self._api_key = (
            api_key
            if api_key is not None
            else (getattr(subq_cfg, "api_key", "") if subq_cfg else "")
        )
        self._endpoint = f"{base_url.rstrip('/')}/systemone"
        self._max_choice_criteria = resolved_max_choice_criteria

    @property
    def budget_model_key(self) -> str:
        """Use the configured SubQ model's Decisions pricing for token usage."""
        return self._model_name

    @override
    async def _classify(self, request: ClassificationRequest) -> ClassificationResult:
        """Call SubQ and return the validated choice for the submitted options."""
        return (await self._classify_with_usage(request)).result

    @override
    async def _classify_with_usage(self, request: ClassificationRequest) -> ClassifierResponse:
        """Call SubQ and preserve token counts for Router accounting."""
        criteria_count = len(request.options) + 1
        if self._max_choice_criteria is not None and criteria_count > self._max_choice_criteria:
            raise ConfigurationError(
                "SubQ classification request exceeds max_choice_criteria including __no_match__",
                provider="subq",
                criteria_count=criteria_count,
                max_choice_criteria=self._max_choice_criteria,
            )
        if not self._api_key:
            raise ModelAuthenticationError(
                "SubQ credentials unavailable",
                provider_info=self._provider_info,
                code="SUBQ_AUTH_ERROR",
            )
        body = self._encode_request(request)
        if len(body) > MAX_REQUEST_BYTES:
            raise ModelResponseFormatError(
                "SubQ request exceeds the Router byte limit",
                provider_info=self._provider_info,
            )

        try:
            response_body = await self._post(body)
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(
                "SubQ request timed out", provider_info=self._provider_info
            ) from exc
        except httpx.RequestError as exc:
            raise ModelError(
                "SubQ transport failed",
                provider_info=self._provider_info,
                code="SUBQ_TRANSPORT_ERROR",
            ) from exc
        return self._parse_response(response_body, request)

    def _encode_request(self, request: ClassificationRequest) -> bytes:
        """Build the SubQ Decisions state and option-id criteria map."""
        state = {"subject": request.subject}
        if request.context is not None:
            state["context"] = request.context
        criteria = {option.option_id: option.description for option in request.options}
        criteria[_NO_MATCH_OPTION] = "None of the authorized options matches the subject."
        instructions = "\n".join(
            part
            for part in (
                request.instructions,
                f"Select the matching authorized option or {_NO_MATCH_OPTION}.",
            )
            if part is not None
        )
        payload: dict[str, object] = {
            "model": self._model_name,
            "state": state,
            "questions": {
                _QUESTION_ID: {
                    "type": "choice",
                    "instructions": instructions,
                    "criteria": criteria,
                }
            },
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    async def _post(self, body: bytes) -> bytes:
        """Send one bounded HTTPS request without following redirects."""
        async with httpx.AsyncClient(
            timeout=_REQUEST_TIMEOUT_SECONDS,
            follow_redirects=False,
        ) as client:
            try:
                async with client.stream(
                    "POST",
                    self._endpoint,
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
                                "SubQ rate limit reached",
                                provider_info=self._provider_info,
                            )
                        if response.status_code in {401, 403}:
                            raise ModelAuthenticationError(
                                "SubQ rejected Router credentials",
                                provider_info=self._provider_info,
                                code="SUBQ_AUTH_ERROR",
                            )
                        if 500 <= response.status_code < 600:
                            response.raise_for_status()
                        if response.is_error:
                            raise ModelError(
                                "SubQ rejected the classification request",
                                provider_info=self._provider_info,
                                code="SUBQ_UPSTREAM_ERROR",
                            )
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                                raise ModelResponseFormatError(
                                    "SubQ response exceeds the Router byte limit",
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
        """Parse one SubQ choice, usage record, and closed answer distribution."""
        try:
            raw: object = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelResponseFormatError(
                "SubQ returned invalid JSON", provider_info=self._provider_info
            ) from exc
        if not is_json_dict(raw):
            raise ModelResponseFormatError(
                "SubQ response must be an object", provider_info=self._provider_info
            )
        resolved_model = raw.get("model")
        if not isinstance(resolved_model, str) or not resolved_model:
            raise ModelResponseFormatError(
                "SubQ response omitted its resolved model", provider_info=self._provider_info
            )
        answers = raw.get("answers")
        if not is_json_dict(answers):
            raise ModelResponseFormatError(
                "SubQ response omitted answers", provider_info=self._provider_info
            )
        answer = answers.get(_QUESTION_ID)
        if not is_json_dict(answer) or answer.get("type") != "choice":
            raise ModelResponseFormatError(
                "SubQ returned a non-choice classification answer",
                provider_info=self._provider_info,
            )

        choice = answer.get("choice")
        allowed_ids = {option.option_id for option in request.options} | {_NO_MATCH_OPTION}
        if not isinstance(choice, str) or choice not in allowed_ids:
            raise ModelResponseFormatError(
                "SubQ selected outside the closed option space",
                provider_info=self._provider_info,
            )
        probabilities = answer.get("probabilities")
        if not is_json_dict(probabilities) or set(probabilities) != allowed_ids:
            raise ModelResponseFormatError(
                "SubQ probabilities do not match the closed option space",
                provider_info=self._provider_info,
            )
        parsed = {
            option_id: _probability(value, self._provider_info)
            for option_id, value in probabilities.items()
        }
        ranked = sorted(parsed.values(), reverse=True)
        if not math.isclose(sum(ranked), 1.0, abs_tol=0.02):
            raise ModelResponseFormatError(
                "SubQ probabilities are not normalized", provider_info=self._provider_info
            )
        if parsed[choice] != ranked[0]:
            raise ModelResponseFormatError(
                "SubQ answer does not match its highest probability",
                provider_info=self._provider_info,
            )
        confidence = _probability(answer.get("confidence"), self._provider_info)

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
                "SubQ result failed answer-space validation", provider_info=self._provider_info
            ) from exc
        usage = _usage(raw.get("usage"), self.budget_model_key, self._provider_info)
        return ClassifierResponse(result=validated_result, usage=usage)


def _usage(
    value: object,
    budget_model_key: str,
    provider_info: ProviderInfo,
) -> UsageStats:
    """Validate SubQ token counts and estimate Router-owned cost."""
    if not is_json_dict(value):
        raise ModelResponseFormatError("SubQ usage is malformed", provider_info=provider_info)
    input_tokens = _token_count(value.get("input_tokens"))
    output_tokens = _token_count(value.get("output_tokens"))
    if input_tokens is None or output_tokens is None:
        raise ModelResponseFormatError(
            "SubQ usage token counts are missing or malformed", provider_info=provider_info
        )
    total_tokens = input_tokens + output_tokens
    if "total_tokens" in value:
        reported_total = _token_count(value.get("total_tokens"))
        if reported_total is None or reported_total != total_tokens:
            raise ModelResponseFormatError(
                "SubQ usage total is inconsistent", provider_info=provider_info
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
            "SubQ returned an invalid probability", provider_info=provider_info
        )
    probability = float(value)
    if not math.isfinite(probability) or probability < 0 or probability > 1:
        raise ModelResponseFormatError(
            "SubQ returned an invalid probability", provider_info=provider_info
        )
    return probability


__all__ = ["SubQClassifier"]

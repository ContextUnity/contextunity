"""Tests for the provider-native OpenAI Decisions classifier."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence

import httpx
import pytest
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest
from contextunity.core.types import is_json_dict, is_object_list

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import OpenAIConfig
from contextunity.router.modules.models.classifier import openai as openai_decisions
from contextunity.router.modules.models.classifier.openai import OpenAIDecisionClassifier
from contextunity.router.modules.models.types import (
    ModelAuthenticationError,
    ModelError,
    ModelRateLimitError,
    ModelResponseFormatError,
    ModelTimeoutError,
    ModelType,
)

pytestmark = pytest.mark.unit

_HTTPX_ASYNC_CLIENT = httpx.AsyncClient


def _request() -> ClassificationRequest:
    return ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "context": "size M",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red"},
                {"option_id": "sku-2", "description": "Trail stove, coyote"},
            ],
        }
    )


def _response(
    *,
    choice: str = "sku-2",
    probabilities: Sequence[Mapping[str, str | float]] | None = None,
) -> dict[str, object]:
    return {
        "model": "gpt-6-luna",
        "answers": [
            {
                "type": "choice",
                "name": "classification",
                "choice": choice,
                "probabilities": probabilities
                or [
                    {"value": "sku-1", "probability": 0.1},
                    {"value": "sku-2", "probability": 0.88},
                    {"value": "__no_match__", "probability": 0.02},
                ],
                "confidence": 0.84,
            }
        ],
        "usage": {"input_tokens": 50, "output_tokens": 2},
    }


def _classifier(api_key: str = "test-openai-key") -> OpenAIDecisionClassifier:
    config = RouterConfig(openai=OpenAIConfig(api_key=api_key))
    return OpenAIDecisionClassifier(config)


def _mock_client(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    transport = httpx.MockTransport(handler)

    def build_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return _HTTPX_ASYNC_CLIENT(
            transport=transport,
            timeout=timeout,
            follow_redirects=follow_redirects,
        )

    monkeypatch.setattr(openai_decisions.httpx, "AsyncClient", build_client)


@pytest.mark.anyio
async def test_decisions_adapter_sends_native_choice_and_returns_closed_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []
    received_authorizations: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        received_authorizations.append(request.headers["Authorization"])
        return httpx.Response(200, json=_response())

    _mock_client(monkeypatch, respond)
    config = RouterConfig(openai=OpenAIConfig(api_key="test-openai-key"))
    classifier = OpenAIDecisionClassifier(config)
    result = await classifier.classify(_request())

    assert classifier.model_type is ModelType.CLASSIFIER
    assert result.model_dump(mode="json") == {
        "status": "selected",
        "selected_option_id": "sku-2",
        "reason_code": "selected",
        "confidence": 0.84,
        "margin": 0.78,
    }
    assert len(requests) == 1
    assert str(requests[0].url) == openai_decisions.DECISIONS_ENDPOINT
    assert received_authorizations == [f"Bearer {config.openai.api_key}"]
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    payload_raw: object = json.loads(requests[0].content)
    assert is_json_dict(payload_raw)
    assert payload_raw.get("model") == "gpt-6-luna"
    assert payload_raw.get("input") == "Subject: supplier offer\n\nContext: size M"
    questions = payload_raw.get("questions")
    assert is_object_list(questions) and len(questions) == 1 and is_json_dict(questions[0])
    question = questions[0]
    assert question.get("type") == "choice"
    choices = question.get("choices")
    assert is_object_list(choices)
    values = [choice.get("value") for choice in choices if is_json_dict(choice)]
    assert values == [
        "sku-1",
        "sku-2",
        "__no_match__",
    ]
    assert "request" not in payload_raw


@pytest.mark.anyio
@pytest.mark.parametrize("failure_kind", ["timeout", "request"])
async def test_decisions_transport_failure_redacts_router_key_from_cause(
    monkeypatch: pytest.MonkeyPatch,
    failure_kind: str,
) -> None:
    api_key = "secret-openai-test-key"
    requests: list[httpx.Request] = []
    sent_router_key: list[bool] = []

    def fail(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        sent_router_key.append(request.headers["Authorization"] == f"Bearer {api_key}")
        if failure_kind == "timeout":
            raise httpx.ReadTimeout("provider timeout", request=request)
        raise httpx.ConnectError("provider unavailable", request=request)

    _mock_client(monkeypatch, fail)

    with pytest.raises(ModelError) as raised:
        await _classifier(api_key).classify(_request(), retry_policy=RetryPolicy(max_attempts=1))

    cause = raised.value.__cause__
    assert isinstance(cause, httpx.RequestError)
    assert cause.request is not None
    assert sent_router_key == [True]
    assert len(requests) == 1
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert cause.request.headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert api_key not in repr(cause)
    if failure_kind == "timeout":
        assert isinstance(raised.value, ModelTimeoutError)
    else:
        assert type(raised.value) is ModelError


@pytest.mark.anyio
async def test_no_match_and_unknown_choice_are_handled_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_match_probabilities = [
        {"value": "sku-1", "probability": 0.03},
        {"value": "sku-2", "probability": 0.02},
        {"value": "__no_match__", "probability": 0.95},
    ]
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            json=_response(choice="__no_match__", probabilities=no_match_probabilities),
        ),
    )
    no_match = await _classifier().classify(_request())
    assert no_match.status == "no_match"
    assert no_match.selected_option_id is None

    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            json=_response(choice="unknown-sku"),
        ),
    )
    with pytest.raises(ModelResponseFormatError, match="closed option space"):
        await _classifier().classify(_request())


@pytest.mark.anyio
async def test_missing_credentials_rate_limit_timeout_and_response_bounds_are_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        pytest.fail("OpenAI Decisions must not call the provider without Router credentials")

    _mock_client(monkeypatch, fail_if_called)
    with pytest.raises(ModelAuthenticationError, match="credentials unavailable"):
        await _classifier(api_key="").classify(_request())

    _mock_client(monkeypatch, lambda _request: httpx.Response(429))
    with pytest.raises(ModelRateLimitError):
        await _classifier().classify(_request())

    for status_code in (401, 403):
        _mock_client(monkeypatch, lambda _request, status=status_code: httpx.Response(status))
        with pytest.raises(ModelAuthenticationError):
            await _classifier().classify(_request())

    def timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    _mock_client(monkeypatch, timeout)
    with pytest.raises(ModelTimeoutError, match="timed out"):
        await _classifier().classify(_request())

    monkeypatch.setattr(openai_decisions, "MAX_RESPONSE_BYTES", 32)
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(200, json=_response()),
    )
    with pytest.raises(ModelResponseFormatError, match="byte limit"):
        await _classifier().classify(_request())


@pytest.mark.anyio
async def test_decisions_rejects_inconsistent_provider_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _response()
    response["usage"] = {"input_tokens": 2, "output_tokens": 1, "total_tokens": 99}
    _mock_client(monkeypatch, lambda _request: httpx.Response(200, json=response))

    with pytest.raises(ModelResponseFormatError, match="usage total is inconsistent"):
        await _classifier().classify(_request())


@pytest.mark.anyio
async def test_decisions_rejects_missing_required_provider_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _response()
    response.pop("usage")
    _mock_client(monkeypatch, lambda _request: httpx.Response(200, json=response))

    with pytest.raises(ModelResponseFormatError, match="usage"):
        await _classifier().classify(_request())

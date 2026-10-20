"""Provider tests for the bounded TypeSafe System One adapter."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import TypeSafeConfig
from contextunity.router.modules.models.llm import jevai
from contextunity.router.modules.models.llm.jevai import JevAILLM
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import (
    ModelAuthenticationError,
    ModelError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponseFormatError,
    ModelTimeoutError,
    ModelType,
    TextPart,
)

pytestmark = pytest.mark.unit

_HTTPX_ASYNC_CLIENT = httpx.AsyncClient
_OPTIONS = ["sku-1", "sku-2", "__no_match__"]


def _envelope(subject: str = "supplier offer") -> str:
    request = ClassificationRequest.model_validate(
        {
            "subject": subject,
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )
    return json.dumps(
        {
            "instructions": "Select the same product or no match.",
            "request": request.model_dump(mode="json"),
        }
    )


def _response(
    choice: str = "sku-2",
    probabilities: dict[str, float] | None = None,
) -> dict[str, object]:
    return {
        "model": "jev-1.13.0",
        "answers": {
            "classification": {
                "type": "choice",
                "choice": choice,
                "probabilities": probabilities
                or {"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02},
                "confidence": 0.84,
            }
        },
        "usage": {"input_tokens": 50, "output_tokens": 2},
    }


def _model(
    *,
    api_key: str = "test-system-one-key",
) -> JevAILLM:
    config = RouterConfig(typesafe=TypeSafeConfig(api_key=api_key))
    model = model_registry.create_llm("typesafe/jev-1.13.0", config=config)
    assert isinstance(model, JevAILLM)
    return model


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

    monkeypatch.setattr(jevai.httpx, "AsyncClient", build_client)


@pytest.mark.anyio
async def test_registered_provider_sends_typed_system_one_choice_and_computes_margin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_response())

    _mock_client(monkeypatch, respond)
    response = await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))

    assert response.raw_provider.provider == "typesafe"
    assert response.raw_provider.model_name == "jev-1.13.0"
    result = json.loads(response.text)
    assert result["status"] == "selected"
    assert result["selected_option_id"] == "sku-2"
    assert "profile_id" not in result
    assert "profile_version" not in result
    assert result["confidence"] == 0.84
    assert result["margin"] == 0.78
    assert response.usage is not None
    assert response.usage.total_tokens == 52
    assert response.usage.total_cost == 0.000003
    assert response.usage.cost_micros == 3
    assert response.usage.input_cost == 0.000003
    assert response.usage.output_cost == 0.0
    assert len(requests) == 1
    assert str(requests[0].url) == jevai.SYSTEM_ONE_ENDPOINT
    assert requests[0].headers["Authorization"] == "Bearer test-system-one-key"
    payload = json.loads(requests[0].content)
    assert payload["state"] == {"subject": "supplier offer"}
    question = payload["questions"]["classification"]
    assert question["type"] == "choice"
    assert question["instructions"] == (
        "Select the same product or no match.\nChoose only a supplied option ID, or __no_match__."
    )
    assert set(question["criteria"]) == set(_OPTIONS)
    assert "profile_id" not in payload
    assert "profile_version" not in payload


@pytest.mark.anyio
async def test_no_match_is_a_closed_result_without_an_option_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    probabilities = {"sku-1": 0.03, "sku-2": 0.02, "__no_match__": 0.95}
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            json=_response(choice="__no_match__", probabilities=probabilities),
        ),
    )

    response = await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))

    result = json.loads(response.text)
    assert result["status"] == "no_match"
    assert result["selected_option_id"] is None
    assert result["margin"] == 0.92


@pytest.mark.anyio
async def test_unknown_choice_id_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            json=_response(
                choice="hallucinated-sku",
                probabilities={"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02},
            ),
        ),
    )

    with pytest.raises(ModelResponseFormatError, match="closed option space"):
        await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))


@pytest.mark.anyio
async def test_probability_keys_must_match_the_submitted_answer_space(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            json=_response(probabilities={"sku-1": 0.1, "invented": 0.88, "__no_match__": 0.02}),
        ),
    )

    with pytest.raises(ModelResponseFormatError, match="probabilities"):
        await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))


@pytest.mark.anyio
async def test_missing_router_key_fails_before_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        pytest.fail("provider must not call System One without Router credentials")

    _mock_client(monkeypatch, fail_if_called)

    with pytest.raises(ModelAuthenticationError, match="TypeSafe credentials unavailable"):
        await _model(api_key="").generate(ModelRequest(parts=[TextPart(text=_envelope())]))


@pytest.mark.anyio
async def test_router_byte_bounds_and_provider_timeouts_are_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(jevai, "MAX_REQUEST_BYTES", 1_024)
    with pytest.raises(ModelResponseFormatError, match="byte limit"):
        await _model().generate(ModelRequest(parts=[TextPart(text=_envelope("x" * 1_500))]))

    def timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    _mock_client(monkeypatch, timeout)
    with pytest.raises(ModelTimeoutError, match="timed out"):
        await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))


@pytest.mark.anyio
async def test_rate_limits_and_oversized_provider_responses_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_client(monkeypatch, lambda _request: httpx.Response(429))
    with pytest.raises(ModelRateLimitError):
        await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))

    for status_code in (401, 403):
        _mock_client(monkeypatch, lambda _request, status=status_code: httpx.Response(status))
        with pytest.raises(ModelAuthenticationError):
            await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))

    large_body = json.dumps(_response()) + (" " * 70_000)
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(200, content=large_body.encode("utf-8")),
    )
    with pytest.raises(ModelResponseFormatError, match="byte limit"):
        await _model().generate(ModelRequest(parts=[TextPart(text=_envelope())]))


def test_provider_accepts_only_typesafe_namespace() -> None:
    config = RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key"))
    assert isinstance(model_registry.create_llm("typesafe/jevai", config=config), JevAILLM)
    with pytest.raises(KeyError, match="unknown key"):
        model_registry.create_llm("jevai/jev-1.13.0", config=config)


@pytest.mark.anyio
async def test_native_jev_classifier_classifies_typed_request_without_prompt_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_response())

    _mock_client(monkeypatch, respond)
    from contextunity.router.modules.models.base import BaseClassifier
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    classifier = JevClassifier(
        RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
        model_name="jev-1.13.0",
    )
    classification_request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )

    result = await classifier.classify(classification_request)

    assert isinstance(classifier, BaseClassifier)
    assert classifier.model_type is ModelType.CLASSIFIER
    assert result.model_dump(mode="json") == {
        "status": "selected",
        "selected_option_id": "sku-2",
        "reason_code": "selected",
        "confidence": 0.84,
        "margin": 0.78,
    }
    assert len(requests) == 1
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    payload = json.loads(requests[0].content)
    assert payload["state"] == {"subject": "supplier offer"}
    question = payload["questions"]["classification"]
    assert question["type"] == "choice"
    assert set(question["criteria"]) == set(_OPTIONS)


@pytest.mark.anyio
async def test_native_jev_classifier_accepts_resolved_model_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_response())

    _mock_client(monkeypatch, respond)
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    classifier = JevClassifier(
        RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
        model_name="jev-latest",
    )
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )

    result = await classifier.classify(request)

    assert result.status == "selected"
    assert result.selected_option_id == "sku-2"
    assert len(requests) == 1
    assert json.loads(requests[0].content)["model"] == "jev-latest"


@pytest.mark.anyio
async def test_native_jev_classifier_returns_no_match_for_reserved_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    probabilities = {"sku-1": 0.03, "sku-2": 0.02, "__no_match__": 0.95}
    requests: list[httpx.Request] = []
    received_authorizations: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        received_authorizations.append(request.headers["Authorization"])
        return httpx.Response(
            200,
            json=_response(choice="__no_match__", probabilities=probabilities),
        )

    _mock_client(
        monkeypatch,
        respond,
    )
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )

    config = RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key"))
    result = await JevClassifier(config).classify(request)

    assert result.status == "no_match"
    assert result.selected_option_id is None
    assert result.reason_code == "no_match"
    assert result.margin == 0.92
    assert received_authorizations == [f"Bearer {config.typesafe.api_key}"]
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"


@pytest.mark.anyio
async def test_native_jev_classifier_rejects_unknown_choice_and_missing_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            json=_response(choice="invented-sku"),
        ),
    )
    classifier = JevClassifier(RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")))
    with pytest.raises(ModelResponseFormatError, match="closed option space"):
        await classifier.classify(request)

    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        pytest.fail("System One must not call the provider without Router credentials")

    _mock_client(monkeypatch, fail_if_called)
    without_key = JevClassifier(RouterConfig(typesafe=TypeSafeConfig(api_key="")))
    with pytest.raises(ModelAuthenticationError, match="credentials unavailable"):
        await without_key.classify(request)


@pytest.mark.anyio
async def test_native_jev_classifier_maps_rate_limits_and_response_bounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier import jev as native_jev
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )
    classifier = JevClassifier(RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")))

    _mock_client(monkeypatch, lambda _request: httpx.Response(429))
    with pytest.raises(ModelRateLimitError):
        await classifier.classify(request)

    for status_code in (401, 403):
        _mock_client(monkeypatch, lambda _request, status=status_code: httpx.Response(status))
        with pytest.raises(ModelAuthenticationError):
            await classifier.classify(request)

    monkeypatch.setattr(native_jev, "MAX_RESPONSE_BYTES", 16)
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(200, json=_response()),
    )
    with pytest.raises(ModelResponseFormatError, match="byte limit"):
        await classifier.classify(request)


@pytest.mark.anyio
@pytest.mark.parametrize("failure_kind", ["timeout", "request"])
async def test_native_jev_transport_failure_redacts_router_key_from_cause(
    monkeypatch: pytest.MonkeyPatch,
    failure_kind: str,
) -> None:
    api_key = "secret-system-one-test-key"
    requests: list[httpx.Request] = []
    sent_router_key: list[bool] = []

    def fail(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        sent_router_key.append(request.headers["Authorization"] == f"Bearer {api_key}")
        if failure_kind == "timeout":
            raise httpx.ReadTimeout("provider timeout", request=request)
        raise httpx.ConnectError("provider unavailable", request=request)

    _mock_client(monkeypatch, fail)
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    classifier = JevClassifier(RouterConfig(typesafe=TypeSafeConfig(api_key=api_key)))
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )

    with pytest.raises(ModelError) as raised:
        await classifier.classify(request, retry_policy=RetryPolicy(max_attempts=1))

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
async def test_native_jev_rejects_inconsistent_provider_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _response()
    response["usage"] = {"input_tokens": 2, "output_tokens": 1, "total_tokens": 99}
    _mock_client(monkeypatch, lambda _request: httpx.Response(200, json=response))
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    classifier = JevClassifier(RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")))

    with pytest.raises(ModelResponseFormatError, match="usage total is inconsistent"):
        await classifier.classify(
            ClassificationRequest.model_validate(
                {
                    "subject": "supplier offer",
                    "options": [
                        {"option_id": "sku-1", "description": "Trail stove, red"},
                        {"option_id": "sku-2", "description": "Trail stove, coyote"},
                    ],
                }
            )
        )


@pytest.mark.anyio
async def test_native_jev_rejects_missing_required_provider_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier.jev import JevClassifier

    response = _response()
    response.pop("usage")
    _mock_client(monkeypatch, lambda _request: httpx.Response(200, json=response))
    classifier = JevClassifier(RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")))
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red"},
                {"option_id": "sku-2", "description": "Trail stove, coyote"},
            ],
        }
    )

    with pytest.raises(ModelResponseFormatError, match="usage"):
        await classifier.classify(request)

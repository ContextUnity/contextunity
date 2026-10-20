"""Tests for the native SubQ Decisions classifier seam."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest
from contextunity.core.types import is_json_dict
from pydantic import ValidationError

from contextunity.router.core import RouterConfig, load_config
from contextunity.router.core.config.providers import SubQConfig
from contextunity.router.modules.models.base import BaseClassifier
from contextunity.router.modules.models.registry import ModelRegistry
from contextunity.router.modules.models.types import (
    ModelAuthenticationError,
    ModelError,
    ModelRateLimitError,
    ModelResponseFormatError,
    ModelTimeoutError,
    ModelType,
)

pytestmark = pytest.mark.unit


@pytest.mark.anyio
async def test_registered_subq_classifier_uses_decisions_schema_and_returns_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api_key = "test-subq-router-key"
    outbound: list[httpx.Request] = []
    received_authorizations: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        outbound.append(request)
        received_authorizations.append(request.headers["Authorization"])
        return httpx.Response(
            200,
            json={
                "model": "subq-snap-preview",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {
                            "sku-1": 0.1,
                            "sku-2": 0.88,
                            "__no_match__": 0.02,
                        },
                        "confidence": 0.88,
                    }
                },
                "usage": {"input_tokens": 50, "output_tokens": 0},
            },
        )

    client_factory = httpx.AsyncClient
    transport = httpx.MockTransport(respond)

    def build_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return client_factory(
            transport=transport,
            timeout=timeout,
            follow_redirects=follow_redirects,
        )

    monkeypatch.setattr(httpx, "AsyncClient", build_client)

    config = RouterConfig.model_validate(
        {
            "subq": {
                "api_key": api_key,
                "default_model": "subq-snap-preview",
            }
        }
    )
    candidates = ModelRegistry().create_classification_candidates(
        "subq/classifier",
        config=config,
    )
    assert len(candidates) == 1
    classifier = candidates[0]
    assert isinstance(classifier, BaseClassifier)
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "context": "size M",
            "instructions": "Match the offer to the same catalogue item.",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
        }
    )

    response = await classifier.classify_with_usage(request)

    assert classifier.model_type is ModelType.CLASSIFIER
    assert response.result.status == "selected"
    assert response.result.selected_option_id == "sku-2"
    assert response.result.confidence == 0.88
    assert response.result.margin == 0.78
    assert response.usage is not None
    assert response.usage.input_tokens == 50
    assert response.usage.output_tokens == 0
    assert response.usage.total_cost == 0.0000025

    assert len(outbound) == 1
    assert str(outbound[0].url) == "https://api.subq.ai/v1/systemone"
    assert received_authorizations == [f"Bearer {api_key}"]
    assert outbound[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert api_key not in repr(outbound[0])

    payload: object = json.loads(outbound[0].content)
    assert is_json_dict(payload)
    assert set(payload) == {"model", "state", "questions"}
    assert payload.get("model") == "subq-snap-preview"

    state = payload.get("state")
    assert is_json_dict(state)
    assert state == {"subject": "supplier offer", "context": "size M"}

    questions = payload.get("questions")
    assert is_json_dict(questions)
    classification = questions.get("classification")
    assert is_json_dict(classification)
    assert set(classification) == {"type", "instructions", "criteria"}
    assert classification.get("type") == "choice"
    instructions = classification.get("instructions")
    assert isinstance(instructions, str)
    assert "Match the offer to the same catalogue item." in instructions
    criteria = classification.get("criteria")
    assert is_json_dict(criteria)
    assert criteria == {
        "sku-1": "Trail stove, red, size M",
        "sku-2": "Trail stove, coyote, size M",
        "__no_match__": "None of the authorized options matches the subject.",
    }


def _request(*, threshold: float | None = None) -> ClassificationRequest:
    """Build the bounded supplier offer used by SubQ provider tests."""
    return ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "context": "size M",
            "instructions": "Match the offer to the same catalogue item.",
            "options": [
                {"option_id": "sku-1", "description": "Trail stove, red, size M"},
                {"option_id": "sku-2", "description": "Trail stove, coyote, size M"},
            ],
            "threshold": threshold,
        }
    )


def _response(
    *,
    choice: str = "sku-2",
    probabilities: dict[str, float] | None = None,
    confidence: float = 0.88,
    answer_type: str = "choice",
    usage: dict[str, int] | None = None,
) -> dict[str, object]:
    """Build a SubQ Decisions response for the fixed two-option request."""
    if probabilities is None:
        probabilities = {"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02}
    payload: dict[str, object] = {
        "model": "subq-snap-preview",
        "answers": {
            "classification": {
                "type": answer_type,
                "choice": choice,
                "probabilities": probabilities,
                "confidence": confidence,
            }
        },
    }
    if usage is not None:
        payload["usage"] = usage
    else:
        payload["usage"] = {"input_tokens": 50, "output_tokens": 0}
    return payload


def _install_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> list[httpx.Request]:
    """Install a deterministic HTTP transport and retain requests for assertions."""
    requests: list[httpx.Request] = []
    client_factory = httpx.AsyncClient

    def record_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    transport = httpx.MockTransport(record_request)

    def build_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return client_factory(
            transport=transport, timeout=timeout, follow_redirects=follow_redirects
        )

    monkeypatch.setattr(httpx, "AsyncClient", build_client)
    return requests


@pytest.mark.anyio
async def test_reserved_choice_returns_no_match_and_low_confidence_becomes_uncertain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = [
        _response(
            choice="__no_match__",
            probabilities={"sku-1": 0.03, "sku-2": 0.02, "__no_match__": 0.95},
            confidence=0.95,
        ),
        _response(confidence=0.75),
    ]
    _install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, request=request, json=responses.pop(0)),
    )
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    no_match = await classifier.classify(_request())

    assert no_match.status == "no_match"
    assert no_match.selected_option_id is None

    uncertain = await classifier.classify(_request(threshold=0.9))

    assert uncertain.status == "uncertain"
    assert uncertain.selected_option_id is None
    assert uncertain.reason_code == "uncertain"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "payload",
    [
        _response(choice="foreign-sku"),
        _response(probabilities={"sku-1": 0.1, "sku-2": 0.88, "foreign-sku": 0.02}),
        _response(answer_type="text"),
        {"model": "subq-snap-preview", "answers": {}},
        {"model": "subq-snap-preview", "answers": {"classification": {"type": "choice"}}},
    ],
)
async def test_malformed_or_out_of_space_answers_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
) -> None:
    _install_transport(monkeypatch, lambda _request: httpx.Response(200, json=payload))
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    with pytest.raises(ModelResponseFormatError):
        await classifier.classify(_request())


@pytest.mark.anyio
async def test_missing_usage_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _response()
    del payload["usage"]
    _install_transport(monkeypatch, lambda _request: httpx.Response(200, json=payload))
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    with pytest.raises(ModelResponseFormatError, match="usage"):
        await classifier.classify(_request())


@pytest.mark.anyio
async def test_missing_credentials_fail_before_http_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, request=request, json=_response()),
    )
    classifier = ModelRegistry().create_classifier("subq/classifier", config=RouterConfig())

    with pytest.raises(ModelAuthenticationError, match="credentials unavailable") as exc_info:
        await classifier.classify(_request())

    assert exc_info.value.code == "SUBQ_AUTH_ERROR"
    assert requests == []


@pytest.mark.anyio
async def test_choice_capacity_counts_reserved_no_match_and_rejects_before_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, request=request, json=_response()),
    )
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
        max_choice_criteria=2,
    )

    with pytest.raises(ConfigurationError, match="including __no_match__"):
        await classifier.classify(_request())

    assert requests == []


def test_choice_capacity_cannot_exceed_subq_api_configuration() -> None:
    with pytest.raises(ConfigurationError, match="between 1 and 255"):
        ModelRegistry().create_classifier(
            "subq/classifier",
            config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
            max_choice_criteria=256,
        )


@pytest.mark.anyio
async def test_subq_accepts_254_product_options_with_reserved_choice_at_api_capacity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    option_ids = [f"sku-{index}" for index in range(254)]
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": option_id, "description": f"Catalogue item {index}"}
                for index, option_id in enumerate(option_ids)
            ],
        }
    )
    probabilities = {option_id: 0.0 for option_id in option_ids}
    probabilities[option_ids[0]] = 0.99
    probabilities["__no_match__"] = 0.01
    response = _response(choice=option_ids[0], probabilities=probabilities)
    requests = _install_transport(
        monkeypatch,
        lambda http_request: httpx.Response(200, request=http_request, json=response),
    )
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
        max_choice_criteria=255,
    )

    result = await classifier.classify(request)

    assert result.status == "selected"
    assert result.selected_option_id == option_ids[0]
    assert len(requests) == 1


@pytest.mark.parametrize("env_name", ["SUBQ_API_KEY", "CU_ROUTER_SUBQ_API_KEY"])
def test_subq_credentials_load_from_supported_environment_names(
    monkeypatch: pytest.MonkeyPatch,
    env_name: str,
) -> None:
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    monkeypatch.delenv("CU_ROUTER_SUBQ_API_KEY", raising=False)
    monkeypatch.delenv("SUBQ_BASE_URL", raising=False)
    monkeypatch.setenv(env_name, "test-subq-env-key")

    assert load_config().subq.api_key == "test-subq-env-key"


def test_subq_base_url_loads_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    monkeypatch.delenv("CU_ROUTER_SUBQ_API_KEY", raising=False)
    monkeypatch.setenv("SUBQ_BASE_URL", "https://subq.example.test/custom")

    assert load_config().subq.base_url == "https://subq.example.test/custom"


def test_subq_config_is_closed_and_keeps_credentials_out_of_repr() -> None:
    config = RouterConfig(subq=SubQConfig(api_key="secret-subq-key"))

    assert "secret-subq-key" not in repr(config.subq)
    assert config.subq.base_url == "https://api.subq.ai/v1"
    assert config.subq.default_model == "subq-snap-preview"
    with pytest.raises(ValidationError):
        config.subq.default_model = "other-model"
    with pytest.raises(ValidationError):
        RouterConfig.model_validate({"subq": {"api_key": "key", "unknown": True}})


def test_subq_base_url_must_use_https() -> None:
    with pytest.raises(ConfigurationError, match="HTTPS"):
        ModelRegistry().create_classifier(
            "subq/classifier",
            config=RouterConfig(subq=SubQConfig(api_key="key", base_url="http://localhost/v1")),
        )


@pytest.mark.anyio
async def test_registry_explicit_credential_overrides_provider_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authorizations: list[str] = []
    used_explicit_key: list[bool] = []

    def respond(request: httpx.Request) -> httpx.Response:
        used_explicit_key.append(
            request.headers["Authorization"] == "Bearer explicit-" + "subq-key"
        )
        assert request.headers["Authorization"] == "Bearer explicit-subq-key"
        authorizations.append("Bearer [REDACTED:Bearer token]")
        authorizations[-1] = request.headers["Authorization"]
        return httpx.Response(200, request=request, json=_response())

    requests = _install_transport(
        monkeypatch,
        respond,
    )
    config = RouterConfig(subq=SubQConfig(api_key="configured-subq-key"))
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=config,
        api_key="explicit-subq-key",
    )

    await classifier.classify(_request())

    assert len(requests) == 1
    assert used_explicit_key == [True]
    assert authorizations == ["Bearer explicit-subq-key"]
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert "explicit-subq-key" not in repr(requests[0])


@pytest.mark.anyio
async def test_request_size_limit_fails_before_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier import subq

    requests = _install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, request=request, json=_response()),
    )
    monkeypatch.setattr(subq, "MAX_REQUEST_BYTES", 1)
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    with pytest.raises(ModelResponseFormatError, match="request.*byte limit"):
        await classifier.classify(_request())

    assert requests == []


@pytest.mark.anyio
async def test_request_above_one_mib_reaches_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_body = b"x" * (1024 * 1024 + 1)
    requests = _install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, request=request, json=_response()),
    )
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    def encode_large_request(_request: ClassificationRequest) -> bytes:
        return request_body

    monkeypatch.setattr(classifier, "_encode_request", encode_large_request)

    await classifier.classify(_request())

    assert len(requests) == 1
    assert requests[0].content == request_body


@pytest.mark.anyio
async def test_response_size_limit_rejects_large_provider_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.classifier import subq

    requests = _install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, request=request, content=b"x" * 33),
    )
    monkeypatch.setattr(subq, "MAX_RESPONSE_BYTES", 32)
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    with pytest.raises(ModelResponseFormatError, match="response.*byte limit"):
        await classifier.classify(_request())

    assert len(requests) == 1
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert "test-subq-key" not in repr(requests[0])


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status_code,error_type",
    [
        (401, ModelAuthenticationError),
        (403, ModelAuthenticationError),
        (429, ModelRateLimitError),
    ],
)
async def test_auth_and_rate_limit_responses_are_typed_and_redacted(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    error_type: type[ModelError],
) -> None:
    requests = _install_transport(
        monkeypatch,
        lambda request: httpx.Response(status_code, request=request),
    )
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    with pytest.raises(error_type) as exc_info:
        await classifier.classify(
            _request(), retry_policy=RetryPolicy(max_attempts=1 if status_code == 429 else 3)
        )

    assert len(requests) == 1
    if status_code in {401, 403}:
        assert exc_info.value.code == "SUBQ_AUTH_ERROR"
    assert "test-subq-key" not in str(exc_info.value)
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert "test-subq-key" not in repr(requests[0])


@pytest.mark.anyio
async def test_timeout_is_typed_and_redacts_transport_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def time_out(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise httpx.ReadTimeout("provider timed out", request=request)

    _install_transport(monkeypatch, time_out)
    classifier = ModelRegistry().create_classifier(
        "subq/classifier",
        config=RouterConfig(subq=SubQConfig(api_key="test-subq-key")),
    )

    with pytest.raises(ModelTimeoutError, match="timed out"):
        await classifier.classify(_request(), retry_policy=RetryPolicy(max_attempts=1))

    assert len(requests) == 1
    assert requests[0].headers["Authorization"] == "Bearer [REDACTED:Bearer token]"
    assert "test-subq-key" not in repr(requests[0])

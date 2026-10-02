"""Provider tests for the bounded TypeSafe System One adapter."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from contextunity.core.classification import JevClassificationRequest
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import JevAIConfig
from contextunity.router.modules.models.llm import jevai
from contextunity.router.modules.models.llm.jevai import JevAILLM
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import (
    ModelError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponseFormatError,
    ModelTimeoutError,
    TextPart,
)

pytestmark = pytest.mark.unit

_HTTPX_ASYNC_CLIENT = httpx.AsyncClient
_OPTIONS = ["sku-1", "sku-2", "__no_match__"]


def _envelope(subject: str = "supplier offer") -> str:
    request = JevClassificationRequest.model_validate(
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
    max_request_bytes: int = 16_384,
    max_response_bytes: int = 32_768,
) -> JevAILLM:
    config = RouterConfig(
        jevai=JevAIConfig(
            api_key=api_key,
            enabled=True,
            max_process_spend_micros=2_688_000,
            max_request_bytes=max_request_bytes,
            max_response_bytes=max_response_bytes,
        )
    )
    model = model_registry.create_llm("jevai/jev-1.13.0", config=config)
    assert isinstance(model, JevAILLM)
    return model


@pytest.fixture(autouse=True)
def skip_graph_admission_for_provider_adapter_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise HTTP parsing independently from the GraphRun admission contract."""
    monkeypatch.setattr(jevai, "require_jev_admission", _allow_jev_admission)


def _allow_jev_admission(model_name: str) -> None:
    _ = model_name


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

    assert response.raw_provider.provider == "jevai"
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

    with pytest.raises(ModelError, match="credentials are unavailable"):
        await _model(api_key="").generate(ModelRequest(parts=[TextPart(text=_envelope())]))


@pytest.mark.anyio
async def test_router_byte_bounds_and_provider_timeouts_are_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ModelResponseFormatError, match="byte limit"):
        await _model(max_request_bytes=1_024).generate(
            ModelRequest(parts=[TextPart(text=_envelope("x" * 1_500))])
        )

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

    large_body = json.dumps(_response()) + (" " * 2_000)
    _mock_client(
        monkeypatch,
        lambda _request: httpx.Response(200, content=large_body.encode("utf-8")),
    )
    with pytest.raises(ModelResponseFormatError, match="byte limit"):
        await _model(max_response_bytes=1_024).generate(
            ModelRequest(parts=[TextPart(text=_envelope())])
        )


def test_provider_model_is_limited_by_router_allowlist() -> None:
    config = RouterConfig(jevai=JevAIConfig(api_key="test-system-one-key"))
    with pytest.raises(ConfigurationError):
        model_registry.create_llm("jevai/jev-unlisted", config=config)

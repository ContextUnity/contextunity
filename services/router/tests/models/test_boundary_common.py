"""Public contracts for shared SDK boundary helpers."""

from types import SimpleNamespace

import pytest

from contextunity.router.modules.models.boundary_common import (
    build_kwargs,
    openai_stream_delta_text,
    resolve_json_object_mode,
    resolve_max_output_tokens,
    resolve_request_field,
)


def test_build_kwargs_omits_only_none_values() -> None:
    """Optional SDK params must be omitted, while falsy values are preserved."""
    actual: dict[str, object] = build_kwargs(
        model="gpt-5-mini",
        max_tokens=None,
        temperature=0.0,
        stream=False,
    )

    assert actual == {
        "model": "gpt-5-mini",
        "temperature": 0.0,
        "stream": False,
    }


def test_resolve_request_field_uses_request_then_provider_then_none() -> None:
    """Generic request values win without suppressing provider-only values."""
    request_value: float | None = resolve_request_field(0.1, 0.7)
    provider_value: str | None = resolve_request_field(None, "provider-value")
    unset_value: int | None = resolve_request_field(None, None)

    assert request_value == 0.1
    assert provider_value == "provider-value"
    assert unset_value is None


def test_resolve_max_output_tokens_preserves_zero_and_provider_fallback() -> None:
    """Token limits distinguish unset from a request-level zero limit."""
    request_value: int | None = resolve_max_output_tokens(
        request_max_output_tokens=256,
        provider_max_tokens=512,
    )
    provider_value: int | None = resolve_max_output_tokens(
        request_max_output_tokens=None,
        provider_max_tokens=512,
    )
    zero_value: int | None = resolve_max_output_tokens(
        request_max_output_tokens=0,
        provider_max_tokens=512,
    )
    unset_value: int | None = resolve_max_output_tokens(
        request_max_output_tokens=None,
        provider_max_tokens=None,
    )

    assert request_value == 256
    assert provider_value == 512
    assert zero_value == 0
    assert unset_value is None


def test_resolve_json_object_mode_applies_request_provider_precedence() -> None:
    """JSON mode accepts provider fallback but an explicit request takes precedence."""
    request_json = resolve_json_object_mode(
        request_response_format="json_object",
        provider_response_format="text",
    )
    provider_json = resolve_json_object_mode(
        request_response_format=None,
        provider_response_format="json_object",
    )
    request_text = resolve_json_object_mode(
        request_response_format="text",
        provider_response_format="json_object",
    )
    unset = resolve_json_object_mode(
        request_response_format=None,
        provider_response_format=None,
    )

    assert request_json
    assert provider_json
    assert not request_text
    assert not unset


def test_openai_stream_delta_text_handles_present_empty_and_missing_parts() -> None:
    """OpenAI-compatible chunks expose text only through a populated first delta."""
    text: str | None = openai_stream_delta_text(
        SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="hi"))],
        )
    )
    empty: str | None = openai_stream_delta_text(SimpleNamespace(choices=[]))
    missing_choices: str | None = openai_stream_delta_text(SimpleNamespace())
    missing_delta: str | None = openai_stream_delta_text(
        SimpleNamespace(choices=[SimpleNamespace()]),
    )
    empty_delta: str | None = openai_stream_delta_text(
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=""))]),
    )

    assert text == "hi"
    assert empty is None
    assert missing_choices is None
    assert missing_delta is None
    assert empty_delta is None


pytestmark = pytest.mark.ordinary

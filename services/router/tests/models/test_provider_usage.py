from __future__ import annotations

from types import SimpleNamespace

import pytest

from contextunity.router.modules.models.provider_usage import (
    langchain_provider_usage_details,
    openai_provider_usage_details,
)


def test_openai_adapter_preserves_reported_unary_detail_subset() -> None:
    usage = SimpleNamespace(
        input_tokens_details=SimpleNamespace(cached_tokens=8, audio_tokens=1),
        output_tokens_details=SimpleNamespace(
            reasoning_tokens=3,
            audio_tokens=0,
            accepted_prediction_tokens=2,
            rejected_prediction_tokens=1,
        ),
    )

    details = openai_provider_usage_details(
        usage=usage,
        input_tokens=10,
        output_tokens=7,
    )

    assert details is not None
    assert details.values == {
        "openai.cached_input_tokens": 8,
        "openai.audio_input_tokens": 1,
        "openai.reasoning_output_tokens": 3,
        "openai.audio_output_tokens": 0,
        "openai.accepted_prediction_output_tokens": 2,
        "openai.rejected_prediction_output_tokens": 1,
    }


def test_google_adapter_preserves_reported_stream_final_details() -> None:
    details = langchain_provider_usage_details(
        provider="vertex",
        usage_metadata={
            "input_token_details": {"cache_read": 6},
            "output_token_details": {"reasoning": 4},
        },
        input_tokens=9,
        output_tokens=5,
    )

    assert details is not None
    assert details.values == {
        "google.cache_read_input_tokens": 6,
        "google.reasoning_output_tokens": 4,
    }


def test_provider_adapter_rejects_bool_and_contradictory_subset() -> None:
    with pytest.raises(ValueError, match="non-negative integer"):
        langchain_provider_usage_details(
            provider="anthropic",
            usage_metadata={"input_token_details": {"cache_read": True}},
            input_tokens=10,
            output_tokens=1,
        )
    with pytest.raises(ValueError, match="exceeds"):
        langchain_provider_usage_details(
            provider="anthropic",
            usage_metadata={"input_token_details": {"cache_read": 11}},
            input_tokens=10,
            output_tokens=1,
        )


pytestmark = pytest.mark.ordinary

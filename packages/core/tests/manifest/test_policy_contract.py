"""Router policy fail-closed parse through ModelsLLMPolicy.model_validate."""

from __future__ import annotations

import pytest
from contextunity.core.manifest.router import ModelsLLMPolicy
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def test_inline_model_policy_preserves_explicit_choice() -> None:
    policy = ModelsLLMPolicy.model_validate({"default": "openai/gpt-5-mini", "pinned_model": "mock/premium"})

    assert policy.pinned_model == "mock/premium"


def test_inline_model_policy_rejects_logical_pin_alias() -> None:
    with pytest.raises(ValidationError, match="provider/model"):
        ModelsLLMPolicy.model_validate({"default": "openai/gpt-5-mini", "pinned_model": "premium"})

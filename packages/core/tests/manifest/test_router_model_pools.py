"""Tests for ModelPoolConfig schema, modality typing, and manifest validation."""

from __future__ import annotations

import pytest
from contextunity.core.manifest.router import ModelPoolConfig
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def test_model_pool_config_defaults_to_llm_modality() -> None:
    """A model pool without an explicit type defaults to 'llm'."""
    pool = ModelPoolConfig.model_validate(
        {
            "strategy": "fallback",
            "models": ["openai/gpt-6-luna", "anthropic/claude-sonnet-5-5"],
        }
    )

    assert pool.type == "llm"
    assert pool.strategy == "fallback"
    assert len(pool.models) == 2
    assert pool.models[0].name == "openai/gpt-6-luna"
    assert pool.models[1].name == "anthropic/claude-sonnet-5-5"


def test_model_pool_config_explicit_modalities() -> None:
    """ModelPoolConfig accepts declared modality types: classifier and embedding."""
    classifier_pool = ModelPoolConfig.model_validate(
        {
            "type": "classifier",
            "strategy": "fallback",
            "models": ["subq/subq-snap-preview", "typesafe/jev-latest"],
        }
    )
    assert classifier_pool.type == "classifier"

    embedding_pool = ModelPoolConfig.model_validate(
        {
            "type": "embedding",
            "strategy": "first_win",
            "models": ["openai/text-embedding-3-small"],
        }
    )
    assert embedding_pool.type == "embedding"


def test_model_pool_config_rejects_invalid_modality_type() -> None:
    """Arbitrary modality strings outside ('llm', 'classifier', 'embedding') are rejected."""
    with pytest.raises(ValidationError):
        ModelPoolConfig.model_validate(
            {
                "type": "reinforcement_learner",
                "strategy": "fallback",
                "models": ["openai/gpt-6-luna"],
            }
        )


def test_model_pool_config_candidate_secret_resolution() -> None:
    """Candidates support string-colon syntax and structured dicts with secret_ref."""
    pool = ModelPoolConfig.model_validate(
        {
            "type": "llm",
            "strategy": "fallback",
            "models": [
                "openai/gpt-6-luna:MY_OPENAI_KEY",
                {"name": "anthropic/claude-sonnet-5-5", "secret_ref": "MY_ANTHROPIC_KEY"},
                {"name": "vertex/gemini-3.7-flash"},
            ],
        }
    )

    assert pool.models[0].name == "openai/gpt-6-luna"
    assert pool.models[0].secret_ref == "MY_OPENAI_KEY"

    assert pool.models[1].name == "anthropic/claude-sonnet-5-5"
    assert pool.models[1].secret_ref == "MY_ANTHROPIC_KEY"

    assert pool.models[2].name == "vertex/gemini-3.7-flash"
    assert pool.models[2].secret_ref is None


def test_model_pool_config_requires_at_least_one_candidate() -> None:
    """Empty candidate lists fail validation."""
    with pytest.raises(ValidationError):
        ModelPoolConfig.model_validate(
            {
                "type": "llm",
                "strategy": "fallback",
                "models": [],
            }
        )

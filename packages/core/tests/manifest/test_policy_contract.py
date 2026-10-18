"""Router policy and domain parsing contracts."""

from __future__ import annotations

import pytest
from contextunity.core.manifest import ContextUnityProject
from contextunity.core.manifest.router import (
    ClassificationProfileConfig,
    ModelsLLMPolicy,
    RouterClassificationSection,
)
from contextunity.core.types import JsonObject
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def test_inline_model_policy_preserves_explicit_choice() -> None:
    policy = ModelsLLMPolicy.model_validate({"default": "openai/gpt-5-mini", "pinned_model": "mock/premium"})

    assert policy.pinned_model == "mock/premium"


def test_inline_model_policy_rejects_logical_pin_alias() -> None:
    with pytest.raises(ValidationError, match="provider/model"):
        ModelsLLMPolicy.model_validate({"default": "openai/gpt-5-mini", "pinned_model": "premium"})


def _parse_router_config(router_config: JsonObject) -> ContextUnityProject:
    return ContextUnityProject.model_validate(
        {
            "apiVersion": "contextunity/v1alpha10",
            "kind": "ContextUnityProject",
            "project": {"id": "tenant_a", "name": "Tenant A"},
            "services": {"router": {"enabled": True}},
            "router": {
                "graph": {"main": {"template": "yaml:retrieval_augmented"}},
                "config": router_config,
            },
        }
    )


def test_router_config_parses_typed_domains_without_policy_wrapper() -> None:
    project = _parse_router_config(
        {
            "models": {"llm": {"default": "openai/gpt-5-mini"}},
            "classification": {
                "profiles": {
                    "product_matcher": {
                        "purpose": "Select the matching canonical item from the submitted candidates.",
                        "confidence_threshold": 0.85,
                        "fallback_strategy": "structured_llm",
                        "allowed_outcomes": ["selected", "no_match", "uncertain"],
                    }
                }
            },
            "allowed_tools": ["execute_test_sql"],
            "prompts_ref": "router/prompts/",
            "memory": {"depth": "deep"},
            "conductor": {"cost_aware_enabled": True},
            "verdict": {"max_node_attempts": 4, "allowed_actions": ["continue", "abort_hard"]},
        }
    )

    assert project.router is not None
    config = project.router.config
    assert config.models is not None
    assert config.models.llm.default == "openai/gpt-5-mini"
    assert isinstance(config.classification, RouterClassificationSection)
    profile = config.classification.profiles["product_matcher"]
    assert isinstance(profile, ClassificationProfileConfig)
    assert profile.confidence_threshold == 0.85
    assert config.allowed_tools == ["execute_test_sql"]
    assert config.prompts_ref == "router/prompts/"
    assert config.models_ref is None
    assert config.memory is not None
    assert config.memory.depth == "deep"
    assert config.conductor is not None
    assert config.conductor.cost_aware_enabled is True
    assert config.verdict is not None
    assert config.verdict.max_node_attempts == 4


def test_router_config_rejects_policy_wrapper() -> None:
    with pytest.raises(ValidationError) as exc:
        _parse_router_config(
            {
                "models": {"llm": {"default": "openai/gpt-5-mini"}},
                "policy": {"models": {"llm": {"default": "openai/gpt-5-mini"}}},
            }
        )

    assert [(error["loc"], error["type"]) for error in exc.value.errors()] == [
        (("router", "config", "policy"), "extra_forbidden"),
    ]


def test_router_config_rejects_missing_model_source() -> None:
    with pytest.raises(ValidationError, match="One of models_ref, models, or model_pools is required"):
        _parse_router_config({"memory": {"depth": "deep"}})

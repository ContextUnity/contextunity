from __future__ import annotations

import pytest
from contextunity.core.manifest import ContextUnityProject
from contextunity.core.sdk.models import (
    ClassificationOption,
    ClassificationRequest,
    ClassificationResult,
    validate_classification_result,
)
from contextunity.core.types import JsonObject
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def _classification_profile() -> JsonObject:
    return {
        "purpose": "Select the matching canonical item from the submitted candidates.",
        "confidence_threshold": 0.85,
        "fallback_strategy": "structured_llm",
        "allowed_outcomes": ["selected", "no_match", "uncertain"],
    }


def _project_manifest(profile: JsonObject) -> JsonObject:
    return {
        "apiVersion": "contextunity/v1alpha8",
        "kind": "ContextUnityProject",
        "project": {"id": "tenant_a", "name": "TenantA"},
        "services": {"router": {"enabled": True}},
        "router": {
            "default_graph": "main",
            "graph": {"main": {"template": "yaml:retrieval_augmented"}},
            "config": {
                "models_ref": "router/models.yaml",
                "classification": {"profiles": {"product_matcher": profile}},
            },
        },
    }


@pytest.mark.xfail(
    strict=True,
    reason="R-101 owns typed router.config.classification support.",
)
def test_router_classification_profile_is_typed_and_uses_sdk_contract() -> None:
    project = ContextUnityProject.model_validate(_project_manifest(_classification_profile()))

    assert project.router is not None
    classification = getattr(project.router.config, "classification")
    assert type(classification).__name__ == "RouterClassificationSection"
    profile = classification.profiles["product_matcher"]
    assert type(profile).__name__ == "ClassificationProfileConfig"
    assert profile.purpose == "Select the matching canonical item from the submitted candidates."
    assert profile.confidence_threshold == 0.85
    assert profile.fallback_strategy == "structured_llm"
    assert profile.allowed_outcomes == ["selected", "no_match", "uncertain"]

    request = ClassificationRequest(
        subject="supplier offer",
        options=[ClassificationOption(option_id="sku-1", description="Canonical item one")],
    )
    result = ClassificationResult(
        status="selected",
        selected_option_id="sku-1",
        reason_code="selected",
    )
    assert validate_classification_result(result, request) is result


@pytest.mark.parametrize(
    ("field", "value"),
    [("provider", "openai"), ("api_key", "redacted")],
)
@pytest.mark.xfail(
    strict=True,
    reason="R-101 owns typed router.config.classification support.",
)
def test_classification_profile_rejects_provider_owned_configuration(field: str, value: str) -> None:
    profile = _classification_profile()
    profile[field] = value

    with pytest.raises(ValidationError) as exc:
        ContextUnityProject.model_validate(_project_manifest(profile))

    expected_location = (
        "router",
        "config",
        "classification",
        "profiles",
        "product_matcher",
        field,
    )
    assert any(error["loc"][:6] == expected_location for error in exc.value.errors())


@pytest.mark.xfail(
    strict=True,
    reason="R-101 owns typed router.config.classification support.",
)
def test_classification_profile_rejects_unknown_outcomes() -> None:
    profile = _classification_profile()
    profile["allowed_outcomes"] = ["selected", "vendor_specific"]

    with pytest.raises(ValidationError) as exc:
        ContextUnityProject.model_validate(_project_manifest(profile))

    expected_location = (
        "router",
        "config",
        "classification",
        "profiles",
        "product_matcher",
        "allowed_outcomes",
    )
    assert any(error["loc"][:6] == expected_location for error in exc.value.errors())

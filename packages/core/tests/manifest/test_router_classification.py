from __future__ import annotations

import pytest
from contextunity.core.manifest import ContextUnityProject
from contextunity.core.manifest.router import (
    ClassificationProfileConfig,
    RouterClassificationSection,
)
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


def _project_manifest(profile: JsonObject, *, profile_id: str = "product_matcher") -> JsonObject:
    return {
        "apiVersion": "contextunity/v1alpha10",
        "kind": "ContextUnityProject",
        "project": {"id": "tenant_a", "name": "TenantA"},
        "services": {"router": {"enabled": True}},
        "router": {
            "default_graph": "main",
            "graph": {"main": {"template": "yaml:retrieval_augmented"}},
            "config": {
                "models_ref": "router/models.yaml",
                "classification": {"profiles": {profile_id: profile}},
            },
        },
    }


def test_router_classification_profile_is_typed_and_uses_sdk_contract() -> None:
    project = ContextUnityProject.model_validate(_project_manifest(_classification_profile()))

    assert project.router is not None
    classification = project.router.config.classification
    assert isinstance(classification, RouterClassificationSection)
    profile = classification.profiles["product_matcher"]
    assert isinstance(profile, ClassificationProfileConfig)
    assert profile.purpose == "Select the matching canonical item from the submitted candidates."
    assert profile.confidence_threshold == 0.85
    assert profile.fallback_strategy == "structured_llm"
    assert profile.allowed_outcomes == ("selected", "no_match", "uncertain")
    assert not hasattr(classification.profiles, "__setitem__")
    assert '"product_matcher"' in project.model_dump_json()

    with pytest.raises(ValidationError):
        setattr(profile, "purpose", "Changed after validation")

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


@pytest.mark.parametrize("profile_id", ["", "   "])
def test_classification_profile_rejects_blank_profile_ids(profile_id: str) -> None:
    with pytest.raises(ValidationError) as exc:
        _ = ContextUnityProject.model_validate(_project_manifest(_classification_profile(), profile_id=profile_id))

    assert any(
        error["loc"][-2:] == ("classification", "profiles") and "profile IDs must not be blank" in error["msg"]
        for error in exc.value.errors()
    )


def test_classification_request_accepts_optional_context_and_threshold_override() -> None:
    option = ClassificationOption(option_id="sku-1", description="Canonical item one")
    legacy_request = ClassificationRequest(subject="supplier offer", options=[option])
    assert legacy_request.context is None
    assert legacy_request.threshold is None

    request = ClassificationRequest(
        subject="supplier offer",
        context="Brand and package details from the supplier feed.",
        options=[option],
        threshold=0.72,
    )
    assert request.context == "Brand and package details from the supplier feed."
    assert request.threshold == 0.72


@pytest.mark.parametrize("threshold", [-0.01, 1.01, float("nan")])
def test_classification_request_rejects_invalid_threshold_override(threshold: float) -> None:
    with pytest.raises(ValidationError):
        _ = ClassificationRequest(subject="supplier offer", options=[], threshold=threshold)


@pytest.mark.parametrize("context", ["", "   ", "x" * 2049])
def test_classification_request_rejects_blank_or_oversized_context(context: str) -> None:
    with pytest.raises(ValidationError):
        _ = ClassificationRequest(subject="supplier offer", context=context, options=[])


def test_invalid_candidate_id_is_a_closed_uncertain_result_reason() -> None:
    result = ClassificationResult(
        status="uncertain",
        selected_option_id=None,
        reason_code="invalid_candidate_id",
    )

    assert result.status == "uncertain"
    assert result.reason_code == "invalid_candidate_id"

    with pytest.raises(ValidationError):
        _ = ClassificationResult(
            status="selected",
            selected_option_id="sku-1",
            reason_code="invalid_candidate_id",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [("provider", "openai"), ("api_key", "redacted"), ("api_url", "https://provider.invalid")],
)
def test_classification_profile_rejects_provider_owned_configuration(field: str, value: str) -> None:
    profile = _classification_profile()
    profile[field] = value

    with pytest.raises(ValidationError) as exc:
        _ = ContextUnityProject.model_validate(_project_manifest(profile))

    expected_location = (
        "router",
        "config",
        "classification",
        "profiles",
        "product_matcher",
        field,
    )
    assert any(error["loc"][:6] == expected_location for error in exc.value.errors())


def test_classification_profile_rejects_unknown_outcomes() -> None:
    profile = _classification_profile()
    profile["allowed_outcomes"] = ["selected", "vendor_specific"]

    with pytest.raises(ValidationError) as exc:
        _ = ContextUnityProject.model_validate(_project_manifest(profile))

    expected_location = (
        "router",
        "config",
        "classification",
        "profiles",
        "product_matcher",
        "allowed_outcomes",
    )
    assert any(error["loc"][:6] == expected_location for error in exc.value.errors())


@pytest.mark.parametrize("threshold", [-0.01, 1.01, float("nan")])
def test_classification_profile_rejects_out_of_range_confidence_threshold(threshold: float) -> None:
    profile = _classification_profile()
    profile["confidence_threshold"] = threshold

    with pytest.raises(ValidationError) as exc:
        _ = ContextUnityProject.model_validate(_project_manifest(profile))

    expected_location = (
        "router",
        "config",
        "classification",
        "profiles",
        "product_matcher",
        "confidence_threshold",
    )
    assert any(error["loc"][:6] == expected_location for error in exc.value.errors())

from __future__ import annotations

from typing import Literal

import pytest
from contextunity.core.sdk import models
from contextunity.core.sdk.types import (
    CLASSIFICATION_MAX_DESCRIPTION_CHARS,
    CLASSIFICATION_MAX_SUBJECT_CHARS,
    ClassificationOption,
    ClassificationRequest,
    ClassificationResult,
    validate_classification_result,
)
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def test_classification_models_are_owned_by_sdk_and_reexported_without_wrappers() -> None:
    assert ClassificationOption is models.ClassificationOption
    assert ClassificationRequest is models.ClassificationRequest
    assert ClassificationResult is models.ClassificationResult
    assert validate_classification_result is models.validate_classification_result
    assert ClassificationRequest.__module__ == "contextunity.core.sdk.models"
    assert CLASSIFICATION_MAX_SUBJECT_CHARS == models.CLASSIFICATION_MAX_SUBJECT_CHARS
    assert CLASSIFICATION_MAX_DESCRIPTION_CHARS == models.CLASSIFICATION_MAX_DESCRIPTION_CHARS


def _request() -> ClassificationRequest:
    return ClassificationRequest(
        subject="supplier offer",
        options=[
            ClassificationOption(option_id="sku-1", description="Canonical item one"),
            ClassificationOption(option_id="sku-2", description="Canonical item two"),
        ],
    )


def test_classification_request_accepts_more_options_than_one_provider_api() -> None:
    options = [ClassificationOption(option_id=f"sku-{index}", description=f"Candidate {index}") for index in range(300)]

    request = ClassificationRequest(subject="supplier offer", options=options)

    assert len(request.options) == len(options)
    assert [option.option_id for option in request.options] == [option.option_id for option in options]


def test_classification_instructions_are_optional_and_bounded_independently_from_context() -> None:
    legacy_request = ClassificationRequest(subject="offer", options=[])
    assert legacy_request.instructions is None

    request = ClassificationRequest(
        subject="offer",
        context="c" * 2048,
        instructions="i" * 2048,
        options=[],
    )
    assert request.context == "c" * 2048
    assert request.instructions == "i" * 2048
    assert request.model_dump(mode="json")["instructions"] == "i" * 2048

    with pytest.raises(ValidationError, match="must not be blank"):
        ClassificationRequest(subject="offer", instructions="  ", options=[])
    with pytest.raises(ValidationError):
        ClassificationRequest(subject="offer", instructions="i" * 2049, options=[])
    with pytest.raises(ValidationError):
        ClassificationRequest(subject="offer", context="c" * 2049, options=[])


def test_empty_option_set_represents_no_match_without_provider_inference() -> None:
    request = ClassificationRequest(subject="unmatched supplier offer", options=[])
    result = ClassificationResult(
        status="no_match",
        selected_option_id=None,
        reason_code="no_match",
    )

    assert validate_classification_result(result, request) is result

    with pytest.raises(ValidationError, match="unique"):
        ClassificationRequest(
            subject="offer",
            options=[
                ClassificationOption(option_id="sku-1", description="One"),
                ClassificationOption(option_id="sku-1", description="Duplicate"),
            ],
        )


def test_classification_result_requires_one_authorized_selected_id() -> None:
    request = _request()
    selected = ClassificationResult(
        status="selected",
        selected_option_id="sku-2",
        reason_code="selected",
        confidence=0.72,
    )
    assert validate_classification_result(selected, request) is selected

    with pytest.raises(ValidationError):
        ClassificationResult(
            status="selected",
            selected_option_id=None,
            reason_code="selected",
        )

    with pytest.raises(ValueError, match="submitted options"):
        validate_classification_result(
            selected.model_copy(update={"selected_option_id": "unauthorized"}),
            request,
        )


@pytest.mark.parametrize("status,reason", [("no_match", "no_match"), ("uncertain", "uncertain")])
def test_non_selection_results_cannot_carry_an_option_id(
    status: Literal["no_match", "uncertain"],
    reason: Literal["no_match", "uncertain"],
) -> None:
    with pytest.raises(ValidationError):
        ClassificationResult(
            status=status,
            selected_option_id="sku-1",
            reason_code=reason,
        )


def test_classification_contract_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ClassificationRequest.model_validate({"subject": "offer", "options": [], "tenant_id": "attacker-selected"})

    with pytest.raises(ValidationError, match="profile_id"):
        ClassificationResult.model_validate(
            {
                "status": "no_match",
                "selected_option_id": None,
                "reason_code": "no_match",
                "profile_id": "commerce_matcher",
            }
        )

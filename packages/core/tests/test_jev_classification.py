from __future__ import annotations

from typing import Literal

import pytest
from contextunity.core.sdk.types import (
    JevClassificationOption,
    JevClassificationRequest,
    JevClassificationResult,
    validate_jev_classification_result,
)
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def _request() -> JevClassificationRequest:
    return JevClassificationRequest(
        subject="supplier offer",
        options=[
            JevClassificationOption(option_id="sku-1", description="Canonical item one"),
            JevClassificationOption(option_id="sku-2", description="Canonical item two"),
        ],
    )


def test_classification_request_is_bounded_and_has_unique_stable_options() -> None:
    with pytest.raises(ValidationError):
        JevClassificationRequest(
            subject="offer",
            options=[JevClassificationOption(option_id="sku-1", description="One")] * 11,
        )


def test_empty_option_set_represents_no_match_without_provider_inference() -> None:
    request = JevClassificationRequest(subject="unmatched supplier offer", options=[])
    result = JevClassificationResult(
        status="no_match",
        selected_option_id=None,
        reason_code="no_match",
    )

    assert validate_jev_classification_result(result, request) is result

    with pytest.raises(ValidationError, match="unique"):
        JevClassificationRequest(
            subject="offer",
            options=[
                JevClassificationOption(option_id="sku-1", description="One"),
                JevClassificationOption(option_id="sku-1", description="Duplicate"),
            ],
        )


def test_classification_result_requires_one_authorized_selected_id() -> None:
    request = _request()
    selected = JevClassificationResult(
        status="selected",
        selected_option_id="sku-2",
        reason_code="selected",
        confidence=0.72,
    )
    assert validate_jev_classification_result(selected, request) is selected

    with pytest.raises(ValidationError):
        JevClassificationResult(
            status="selected",
            selected_option_id=None,
            reason_code="selected",
        )

    with pytest.raises(ValueError, match="submitted options"):
        validate_jev_classification_result(
            selected.model_copy(update={"selected_option_id": "unauthorized"}),
            request,
        )


@pytest.mark.parametrize("status,reason", [("no_match", "no_match"), ("uncertain", "uncertain")])
def test_non_selection_results_cannot_carry_an_option_id(
    status: Literal["no_match", "uncertain"],
    reason: Literal["no_match", "uncertain"],
) -> None:
    with pytest.raises(ValidationError):
        JevClassificationResult(
            status=status,
            selected_option_id="sku-1",
            reason_code=reason,
        )


def test_classification_contract_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        JevClassificationRequest.model_validate({"subject": "offer", "options": [], "tenant_id": "attacker-selected"})

    with pytest.raises(ValidationError, match="profile_id"):
        JevClassificationResult.model_validate(
            {
                "status": "no_match",
                "selected_option_id": None,
                "reason_code": "no_match",
                "profile_id": "commerce_matcher",
            }
        )
